"""Repeatable benchmarks with correctness gates and robust summary statistics."""

from __future__ import annotations

import gc
import json
import math
import time
from pathlib import Path
from typing import Sequence

import numpy as np
import pandas as pd

from .cube import InMemoryBUC, VectorizedCube, cubes_equal


def scale_rows(data: pd.DataFrame, target_rows: int) -> pd.DataFrame:
    if target_rows < 1:
        raise ValueError("target_rows must be positive.")
    if data.empty:
        raise ValueError("Cannot scale an empty dataset.")
    repeats = math.ceil(target_rows / len(data))
    return pd.concat([data] * repeats, ignore_index=True).iloc[:target_rows].copy()


def run_benchmark(
    data: pd.DataFrame,
    dimensions: Sequence[str],
    measure: str,
    *,
    min_support: int = 100,
    target_rows: int = 100_000,
    runs: int = 20,
    warmups: int = 2,
) -> tuple[pd.DataFrame, dict[str, object]]:
    if not 10 <= runs <= 30:
        raise ValueError("runs must be between 10 and 30 for this benchmark protocol.")
    if target_rows < 100_000:
        raise ValueError("target_rows must be at least 100,000.")
    if warmups < 1:
        raise ValueError("At least one warm-up run is required.")

    scaled = scale_rows(data, target_rows)
    engines = {
        "in_memory_buc": InMemoryBUC(dimensions, measure, min_support),
        "vectorized_cube": VectorizedCube(dimensions, measure, min_support),
    }

    baseline = engines["in_memory_buc"].compute(scaled)
    optimized = engines["vectorized_cube"].compute(scaled)
    if not cubes_equal(baseline, optimized, dimensions):
        raise AssertionError("Optimization correctness gate failed: cube outputs differ.")

    for _ in range(warmups):
        for engine in engines.values():
            engine.compute(scaled)

    timings: list[dict[str, object]] = []
    engine_names = list(engines)
    for run_number in range(1, runs + 1):
        order = engine_names if run_number % 2 else list(reversed(engine_names))
        for engine_name in order:
            gc.collect()
            start = time.perf_counter()
            result = engines[engine_name].compute(scaled)
            elapsed = time.perf_counter() - start
            if len(result) != len(baseline):
                raise AssertionError(f"{engine_name} returned a different number of cube cells.")
            timings.append(
                {
                    "run": run_number,
                    "engine": engine_name,
                    "runtime_seconds": elapsed,
                    "input_rows": target_rows,
                    "result_cells": len(result),
                    "min_support_count": min_support,
                }
            )

    detailed = pd.DataFrame(timings).sort_values(["engine", "run"]).reset_index(drop=True)
    engines_summary: dict[str, dict[str, float | int]] = {}
    for engine_name, group in detailed.groupby("engine"):
        values = group["runtime_seconds"].to_numpy()
        q1, median, q3 = np.percentile(values, [25, 50, 75])
        engines_summary[engine_name] = {
            "runs": int(len(values)),
            "median_seconds": float(median),
            "q1_seconds": float(q1),
            "q3_seconds": float(q3),
            "iqr_seconds": float(q3 - q1),
        }

    standard_median = float(engines_summary["in_memory_buc"]["median_seconds"])
    optimized_median = float(engines_summary["vectorized_cube"]["median_seconds"])
    summary: dict[str, object] = {
        "input_rows": target_rows,
        "runs_per_engine": runs,
        "warmups_per_engine": warmups,
        "min_support_count": min_support,
        "result_cells": len(baseline),
        "outputs_identical": True,
        "engines": engines_summary,
        "median_speedup_standard_over_vectorized": standard_median / optimized_median,
    }
    return detailed, summary


def write_benchmark(
    input_csv: str | Path,
    detailed_csv: str | Path,
    summary_json: str | Path,
    dimensions: Sequence[str],
    measure: str,
    *,
    min_support: int = 100,
    target_rows: int = 100_000,
    runs: int = 20,
    warmups: int = 2,
) -> dict[str, object]:
    data = pd.read_csv(input_csv)
    detailed, summary = run_benchmark(
        data,
        dimensions,
        measure,
        min_support=min_support,
        target_rows=target_rows,
        runs=runs,
        warmups=warmups,
    )
    detailed_path = Path(detailed_csv)
    summary_path = Path(summary_json)
    detailed_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    detailed.to_csv(detailed_path, index=False)
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    return summary

