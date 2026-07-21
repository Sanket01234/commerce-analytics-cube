"""Command-line entry points for the complete reproducible workflow."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

import pandas as pd

from .benchmark import write_benchmark
from .cube import ExternalMemoryCube, InMemoryBUC, VectorizedCube, cubes_equal
from .profiles import write_profiles
from .warehouse import build_warehouse


DEFAULT_DIMENSIONS = (
    "Subscription_Tier",
    "Common_Keywords",
    "Customer_Satisfaction_Post_Refund",
)
DEFAULT_MEASURE = "Revenue_Generated"


def _dimensions(value: str) -> tuple[str, ...]:
    dimensions = tuple(item.strip() for item in value.split(",") if item.strip())
    if not dimensions:
        raise argparse.ArgumentTypeError("Provide at least one comma-separated dimension.")
    return dimensions


def _write_json(payload: object) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True, default=str))


def _cube_command(args: argparse.Namespace) -> dict[str, object]:
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if args.mode == "external":
        engine = ExternalMemoryCube(
            args.dimensions,
            args.measure,
            args.min_support,
            args.max_cells_in_memory,
        )
        return engine.compute_to_csv(args.input, output, database_path=args.state_database)

    data = pd.read_csv(args.input)
    engine = (
        InMemoryBUC(args.dimensions, args.measure, args.min_support)
        if args.mode == "buc"
        else VectorizedCube(args.dimensions, args.measure, args.min_support)
    )
    result = engine.compute(data)
    result.to_csv(output, index=False)
    return {"source_rows": len(data), "result_cells": len(result), "mode": args.mode}


def run_all(
    raw_part1: str | Path,
    part2_csv: str | Path,
    output_dir: str | Path,
    *,
    runs: int = 20,
    target_rows: int = 100_000,
    overwrite: bool = False,
) -> dict[str, object]:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    dimensions = DEFAULT_DIMENSIONS
    measure = DEFAULT_MEASURE

    warehouse_summary = build_warehouse(
        raw_part1,
        output / "commerce_warehouse.duckdb",
        overwrite=overwrite,
    )

    data = pd.read_csv(part2_csv)
    buc = InMemoryBUC(dimensions, measure, min_support=100).compute(data)
    vectorized = VectorizedCube(dimensions, measure, min_support=100).compute(data)
    if not cubes_equal(buc, vectorized, dimensions):
        raise AssertionError("In-memory BUC and vectorized cube do not match.")
    buc.to_csv(output / "cube_buc.csv", index=False)
    vectorized.to_csv(output / "cube_vectorized.csv", index=False)

    external_path = output / "cube_external.csv"
    external_stats = ExternalMemoryCube(
        dimensions,
        measure,
        min_support=100,
        max_cells_in_memory=50,
    ).compute_to_csv(part2_csv, external_path, database_path=output / "cube_state.sqlite")
    external = pd.read_csv(external_path, dtype={dimension: str for dimension in dimensions})
    if not cubes_equal(buc, external, dimensions, atol=1e-4):
        raise AssertionError("External-memory cube and in-memory BUC do not match.")

    profile_summary = write_profiles(
        part2_csv,
        output / "recurring_profiles.csv",
        output / "profile_thresholds.json",
        min_support=0.005,
    )
    benchmark_summary = write_benchmark(
        part2_csv,
        output / "benchmark_runs.csv",
        output / "benchmark_summary.json",
        dimensions,
        measure,
        min_support=100,
        target_rows=target_rows,
        runs=runs,
        warmups=2,
    )

    summary = {
        "warehouse": warehouse_summary,
        "cube": {
            "source_rows": len(data),
            "result_cells": len(buc),
            "all_engines_identical": True,
            "external": external_stats,
        },
        "profiles": profile_summary,
        "benchmark": benchmark_summary,
    }
    (output / "run_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True, default=str), encoding="utf-8"
    )
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Commerce analytics portfolio project")
    subparsers = parser.add_subparsers(dest="command", required=True)

    warehouse = subparsers.add_parser("build-warehouse", help="Build and validate the DuckDB star schema")
    warehouse.add_argument("--raw-dir", required=True)
    warehouse.add_argument("--database", required=True)
    warehouse.add_argument("--snapshot-date")
    warehouse.add_argument("--overwrite", action="store_true")

    cube = subparsers.add_parser("cube", help="Compute a validated data cube")
    cube.add_argument("--input", required=True)
    cube.add_argument("--output", required=True)
    cube.add_argument("--mode", choices=("buc", "vectorized", "external"), default="buc")
    cube.add_argument("--dimensions", type=_dimensions, default=DEFAULT_DIMENSIONS)
    cube.add_argument("--measure", default=DEFAULT_MEASURE)
    cube.add_argument("--min-support", type=int, default=100)
    cube.add_argument("--max-cells-in-memory", type=int, default=50_000)
    cube.add_argument("--state-database")

    profiles = subparsers.add_parser("profiles", help="Extract generalized recurring profiles")
    profiles.add_argument("--input", required=True)
    profiles.add_argument("--output", required=True)
    profiles.add_argument("--thresholds", required=True)
    profiles.add_argument("--min-support", type=float, default=0.005)

    benchmark = subparsers.add_parser("benchmark", help="Run 10-30 repeated correctness-gated benchmarks")
    benchmark.add_argument("--input", required=True)
    benchmark.add_argument("--detailed-output", required=True)
    benchmark.add_argument("--summary-output", required=True)
    benchmark.add_argument("--dimensions", type=_dimensions, default=DEFAULT_DIMENSIONS)
    benchmark.add_argument("--measure", default=DEFAULT_MEASURE)
    benchmark.add_argument("--min-support", type=int, default=100)
    benchmark.add_argument("--rows", type=int, default=100_000)
    benchmark.add_argument("--runs", type=int, default=20)
    benchmark.add_argument("--warmups", type=int, default=2)

    complete = subparsers.add_parser("run-all", help="Run the complete validated project workflow")
    complete.add_argument("--raw-part1", default="data/raw/part1")
    complete.add_argument("--part2-csv", default="data/raw/marketing_campaigns.csv")
    complete.add_argument("--output-dir", default="outputs")
    complete.add_argument("--rows", type=int, default=100_000)
    complete.add_argument("--runs", type=int, default=20)
    complete.add_argument("--overwrite", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    if args.command == "build-warehouse":
        result = build_warehouse(
            args.raw_dir,
            args.database,
            snapshot_date=args.snapshot_date,
            overwrite=args.overwrite,
        )
    elif args.command == "cube":
        result = _cube_command(args)
    elif args.command == "profiles":
        result = write_profiles(
            args.input,
            args.output,
            args.thresholds,
            min_support=args.min_support,
        )
    elif args.command == "benchmark":
        result = write_benchmark(
            args.input,
            args.detailed_output,
            args.summary_output,
            args.dimensions,
            args.measure,
            min_support=args.min_support,
            target_rows=args.rows,
            runs=args.runs,
            warmups=args.warmups,
        )
    else:
        result = run_all(
            args.raw_part1,
            args.part2_csv,
            args.output_dir,
            runs=args.runs,
            target_rows=args.rows,
            overwrite=args.overwrite,
        )
    _write_json(result)
