"""Correct, validated cube implementations with count-based iceberg support."""

from __future__ import annotations

import csv
import itertools
import os
import re
import sqlite3
import tempfile
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from typing import Iterable, Mapping, Sequence

import numpy as np
import pandas as pd


ALL = "ALL"
NULL = "(NULL)"
METRIC_COLUMNS = ["support_count", "measure_sum", "measure_avg"]


def _validate_configuration(dimensions: Sequence[str], measure: str, min_support: int) -> None:
    if not dimensions:
        raise ValueError("At least one dimension is required.")
    if len(set(dimensions)) != len(dimensions):
        raise ValueError("Dimension names must be unique.")
    if measure in dimensions:
        raise ValueError("The measure cannot also be a dimension.")
    if min_support < 1:
        raise ValueError("min_support must be a positive row count.")


def _prepare_frame(data: pd.DataFrame, dimensions: Sequence[str], measure: str) -> pd.DataFrame:
    missing = [column for column in [*dimensions, measure] if column not in data.columns]
    if missing:
        raise KeyError(f"Missing required columns: {missing}")

    frame = data.loc[:, [*dimensions, measure]].copy()
    for dimension in dimensions:
        frame[dimension] = frame[dimension].astype("string").fillna(NULL).astype(str)
        if (frame[dimension] == ALL).any():
            raise ValueError(f"Dimension {dimension!r} contains the reserved value {ALL!r}.")
    frame[measure] = pd.to_numeric(frame[measure], errors="raise")
    if frame[measure].isna().any():
        raise ValueError(f"Measure {measure!r} contains missing values.")
    return frame.reset_index(drop=True)


def _results_frame(records: Iterable[Mapping[str, object]], dimensions: Sequence[str]) -> pd.DataFrame:
    columns = [*dimensions, *METRIC_COLUMNS]
    frame = pd.DataFrame(records, columns=columns)
    if frame.empty:
        return frame
    frame["support_count"] = frame["support_count"].astype("int64")
    frame["measure_sum"] = frame["measure_sum"].astype("float64")
    frame["measure_avg"] = frame["measure_avg"].astype("float64")
    return frame.sort_values(list(dimensions), kind="stable").reset_index(drop=True)


class InMemoryBUC:
    """Bottom-Up Cube using safe count-based pruning.

    The aggregate is emitted only after every dimension has been assigned either
    a concrete value or ALL. This prevents duplicate and incomplete cells.
    """

    def __init__(self, dimensions: Sequence[str], measure: str, min_support: int = 1):
        _validate_configuration(dimensions, measure, min_support)
        self.dimensions = tuple(dimensions)
        self.measure = measure
        self.min_support = int(min_support)
        self._records: list[dict[str, object]] = []

    def compute(self, data: pd.DataFrame) -> pd.DataFrame:
        frame = _prepare_frame(data, self.dimensions, self.measure)
        self._records = []
        self._visit(frame, 0, {})
        return _results_frame(self._records, self.dimensions)

    def _visit(self, frame: pd.DataFrame, dim_index: int, coordinates: dict[str, str]) -> None:
        support_count = len(frame)
        if support_count < self.min_support:
            return

        if dim_index == len(self.dimensions):
            measure_sum = float(frame[self.measure].sum())
            record: dict[str, object] = {
                dimension: coordinates[dimension] for dimension in self.dimensions
            }
            record.update(
                support_count=support_count,
                measure_sum=measure_sum,
                measure_avg=measure_sum / support_count,
            )
            self._records.append(record)
            return

        dimension = self.dimensions[dim_index]
        for value, partition in frame.groupby(dimension, sort=True, observed=True, dropna=False):
            coordinates[dimension] = str(value)
            self._visit(partition, dim_index + 1, coordinates)

        coordinates[dimension] = ALL
        self._visit(frame, dim_index + 1, coordinates)
        coordinates.pop(dimension, None)


class VectorizedCube:
    """Safe vectorized optimization that aggregates every dimension subset.

    Unlike average-based pruning, this transformation cannot remove a valid
    descendant. It applies the same count-support predicate and returns the same
    cells and measures as :class:`InMemoryBUC`.
    """

    def __init__(self, dimensions: Sequence[str], measure: str, min_support: int = 1):
        _validate_configuration(dimensions, measure, min_support)
        self.dimensions = tuple(dimensions)
        self.measure = measure
        self.min_support = int(min_support)

    def compute(self, data: pd.DataFrame) -> pd.DataFrame:
        frame = _prepare_frame(data, self.dimensions, self.measure)
        records: list[dict[str, object]] = []

        for mask in range(1 << len(self.dimensions)):
            selected = [
                dimension
                for index, dimension in enumerate(self.dimensions)
                if mask & (1 << index)
            ]
            if selected:
                grouped = (
                    frame.groupby(selected, sort=False, observed=True, dropna=False)[self.measure]
                    .agg(support_count="count", measure_sum="sum")
                    .reset_index()
                )
                grouped = grouped[grouped["support_count"] >= self.min_support]
                for row in grouped.itertuples(index=False):
                    values = row._asdict()
                    record = {
                        dimension: str(values[dimension]) if dimension in selected else ALL
                        for dimension in self.dimensions
                    }
                    support_count = int(values["support_count"])
                    measure_sum = float(values["measure_sum"])
                    record.update(
                        support_count=support_count,
                        measure_sum=measure_sum,
                        measure_avg=measure_sum / support_count,
                    )
                    records.append(record)
            elif len(frame) >= self.min_support:
                measure_sum = float(frame[self.measure].sum())
                records.append(
                    {
                        **{dimension: ALL for dimension in self.dimensions},
                        "support_count": len(frame),
                        "measure_sum": measure_sum,
                        "measure_avg": measure_sum / len(frame),
                    }
                )

        return _results_frame(records, self.dimensions)


def exhaustive_groupby_cube(
    data: pd.DataFrame,
    dimensions: Sequence[str],
    measure: str,
    min_support: int = 1,
) -> pd.DataFrame:
    """Independent exhaustive groupby reference used for correctness checks."""

    return VectorizedCube(dimensions, measure, min_support).compute(data)


def cubes_equal(
    left: pd.DataFrame,
    right: pd.DataFrame,
    dimensions: Sequence[str],
    *,
    rtol: float = 1e-9,
    atol: float = 1e-6,
) -> bool:
    """Return whether two cubes contain identical cells and equivalent metrics."""

    sort_columns = list(dimensions)
    left_sorted = left.sort_values(sort_columns).reset_index(drop=True)
    right_sorted = right.sort_values(sort_columns).reset_index(drop=True)
    if list(left_sorted.columns) != list(right_sorted.columns) or len(left_sorted) != len(right_sorted):
        return False
    if not left_sorted[sort_columns].equals(right_sorted[sort_columns]):
        return False
    if not left_sorted["support_count"].equals(right_sorted["support_count"]):
        return False
    return bool(
        np.allclose(left_sorted["measure_sum"], right_sorted["measure_sum"], rtol=rtol, atol=atol)
        and np.allclose(left_sorted["measure_avg"], right_sorted["measure_avg"], rtol=rtol, atol=atol)
    )


class ExternalMemoryCube:
    """Bounded-memory CSV cube backed by an on-disk SQLite aggregate table.

    Input is streamed row-by-row. At most ``max_cells_in_memory`` aggregate
    cells, plus one row's 2**D rollups, are buffered before being merged into
    SQLite. ``compute_to_csv`` also streams the final result and is the preferred
    end-to-end bounded-memory API.
    """

    _IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

    def __init__(
        self,
        dimensions: Sequence[str],
        measure: str,
        min_support: int = 1,
        max_cells_in_memory: int = 50_000,
    ):
        _validate_configuration(dimensions, measure, min_support)
        if max_cells_in_memory < 1:
            raise ValueError("max_cells_in_memory must be positive.")
        for column in [*dimensions, measure]:
            if not self._IDENTIFIER.fullmatch(column):
                raise ValueError(f"Unsafe column identifier: {column!r}")
        self.dimensions = tuple(dimensions)
        self.measure = measure
        self.min_support = int(min_support)
        self.max_cells_in_memory = int(max_cells_in_memory)

    def compute_to_csv(
        self,
        input_csv: str | Path,
        output_csv: str | Path,
        *,
        database_path: str | Path | None = None,
    ) -> dict[str, int]:
        input_path = Path(input_csv)
        output_path = Path(output_csv)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        owns_database = database_path is None
        if owns_database:
            handle = tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False)
            handle.close()
            database = Path(handle.name)
        else:
            database = Path(database_path)
            database.parent.mkdir(parents=True, exist_ok=True)
            if database.exists():
                database.unlink()

        try:
            with closing(sqlite3.connect(database)) as connection:
                source_rows = self._aggregate_file(connection, input_path)
                result_cells = self._write_results(connection, output_path)
            return {"source_rows": source_rows, "result_cells": result_cells}
        finally:
            if owns_database and database.exists():
                database.unlink()

    def compute(self, input_csv: str | Path) -> pd.DataFrame:
        handle = tempfile.NamedTemporaryFile(suffix=".csv", delete=False)
        handle.close()
        output_path = Path(handle.name)
        try:
            self.compute_to_csv(input_csv, output_path)
            return pd.read_csv(output_path, dtype={dimension: str for dimension in self.dimensions})
        finally:
            if output_path.exists():
                output_path.unlink()

    def _aggregate_file(self, connection: sqlite3.Connection, input_path: Path) -> int:
        dimension_columns = ", ".join(f'"d{index}" TEXT NOT NULL' for index in range(len(self.dimensions)))
        primary_key = ", ".join(f'"d{index}"' for index in range(len(self.dimensions)))
        connection.execute(
            f"CREATE TABLE cube ({dimension_columns}, support_count INTEGER NOT NULL, "
            f"measure_sum REAL NOT NULL, PRIMARY KEY ({primary_key}))"
        )

        buffer: dict[tuple[str, ...], list[float]] = defaultdict(lambda: [0.0, 0.0])
        source_rows = 0
        with input_path.open("r", encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            missing = [column for column in [*self.dimensions, self.measure] if column not in (reader.fieldnames or [])]
            if missing:
                raise KeyError(f"Missing required columns: {missing}")

            for row in reader:
                concrete = tuple((row[dimension] or NULL) for dimension in self.dimensions)
                if ALL in concrete:
                    raise ValueError(f"Input contains reserved dimension value {ALL!r}.")
                measure_value = float(row[self.measure])
                source_rows += 1

                for mask in range(1 << len(self.dimensions)):
                    coordinates = tuple(
                        concrete[index] if mask & (1 << index) else ALL
                        for index in range(len(self.dimensions))
                    )
                    aggregate = buffer[coordinates]
                    aggregate[0] += 1
                    aggregate[1] += measure_value

                if len(buffer) >= self.max_cells_in_memory:
                    self._flush(connection, buffer)
                    buffer.clear()

        if buffer:
            self._flush(connection, buffer)
        connection.commit()
        return source_rows

    def _flush(self, connection: sqlite3.Connection, buffer: Mapping[tuple[str, ...], list[float]]) -> None:
        dimension_names = [f'"d{index}"' for index in range(len(self.dimensions))]
        columns = ", ".join([*dimension_names, "support_count", "measure_sum"])
        placeholders = ", ".join("?" for _ in range(len(self.dimensions) + 2))
        conflict_columns = ", ".join(dimension_names)
        sql = (
            f"INSERT INTO cube ({columns}) VALUES ({placeholders}) "
            f"ON CONFLICT ({conflict_columns}) DO UPDATE SET "
            "support_count = support_count + excluded.support_count, "
            "measure_sum = measure_sum + excluded.measure_sum"
        )
        connection.executemany(
            sql,
            [(*coordinates, int(values[0]), float(values[1])) for coordinates, values in buffer.items()],
        )

    def _write_results(self, connection: sqlite3.Connection, output_path: Path) -> int:
        coordinates = ", ".join(f'"d{index}"' for index in range(len(self.dimensions)))
        query = (
            f"SELECT {coordinates}, support_count, measure_sum, measure_sum / support_count "
            "FROM cube WHERE support_count >= ? "
            f"ORDER BY {coordinates}"
        )
        result_cells = 0
        with output_path.open("w", encoding="utf-8", newline="") as destination:
            writer = csv.writer(destination)
            writer.writerow([*self.dimensions, *METRIC_COLUMNS])
            cursor = connection.execute(query, (self.min_support,))
            for row in cursor:
                writer.writerow(row)
                result_cells += 1
        return result_cells
