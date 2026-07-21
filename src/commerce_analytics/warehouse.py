"""Build and validate the DuckDB dimensional warehouse."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path


REQUIRED_FILES = (
    "brands.csv",
    "categories.csv",
    "customers.csv",
    "orders.csv",
    "order_items.csv",
    "products.csv",
    "staffs.csv",
    "stocks.csv",
    "stores.csv",
)


def _sql_directory() -> Path:
    return Path(__file__).resolve().parents[2] / "sql"


def build_warehouse(
    raw_dir: str | Path,
    database_path: str | Path,
    *,
    snapshot_date: str | date | None = None,
    overwrite: bool = False,
) -> dict[str, object]:
    """Build the warehouse atomically and return validation metrics."""

    try:
        import duckdb
    except ImportError as exc:  # pragma: no cover - exercised in dependency setup
        raise RuntimeError("DuckDB is required. Install dependencies from requirements.txt.") from exc

    raw_path = Path(raw_dir).resolve()
    missing = [name for name in REQUIRED_FILES if not (raw_path / name).is_file()]
    if missing:
        raise FileNotFoundError(f"Missing source files in {raw_path}: {missing}")

    target = Path(database_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and not overwrite:
        raise FileExistsError(f"Database already exists: {target}. Use --overwrite to replace it.")

    temporary = target.with_suffix(target.suffix + ".tmp")
    if temporary.exists():
        temporary.unlink()

    connection = duckdb.connect(str(temporary))
    try:
        for filename in REQUIRED_FILES:
            table_name = "stg_" + Path(filename).stem
            connection.execute(
                f"CREATE TEMP TABLE {table_name} AS "
                "SELECT * FROM read_csv_auto(?, header = true, nullstr = 'NULL', sample_size = -1)",
                [str(raw_path / filename)],
            )

        if snapshot_date is None:
            snapshot_value = connection.execute(
                "SELECT MAX(CAST(order_date AS DATE)) FROM stg_orders"
            ).fetchone()[0]
        else:
            snapshot_value = str(snapshot_date)
        connection.execute(
            "CREATE TEMP TABLE etl_parameters AS SELECT CAST(? AS DATE) AS snapshot_date",
            [snapshot_value],
        )

        sql_dir = _sql_directory()
        connection.execute((sql_dir / "01_schema.sql").read_text(encoding="utf-8"))
        connection.execute((sql_dir / "02_load.sql").read_text(encoding="utf-8"))
        validation = validate_warehouse(connection)
    except Exception:
        connection.close()
        if temporary.exists():
            temporary.unlink()
        raise
    else:
        connection.close()

    if target.exists():
        target.unlink()
    os.replace(temporary, target)
    return {**validation, "database": str(target), "snapshot_date": str(snapshot_value)}


def validate_warehouse(connection) -> dict[str, object]:
    """Fail fast if row counts, keys, measures, or date coverage are invalid."""

    counts = {
        table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in (
            "dim_date",
            "dim_customer",
            "dim_product",
            "dim_store",
            "dim_staff",
            "fact_sales",
            "fact_inventory_snapshot",
        )
    }
    source_sales = connection.execute("SELECT COUNT(*) FROM stg_order_items").fetchone()[0]
    source_inventory = connection.execute("SELECT COUNT(*) FROM stg_stocks").fetchone()[0]
    if counts["fact_sales"] != source_sales:
        raise AssertionError("Sales fact row count does not match order-item source grain.")
    if counts["fact_inventory_snapshot"] != source_inventory:
        raise AssertionError("Inventory fact row count does not match stock source grain.")

    duplicate_sales = connection.execute(
        "SELECT COUNT(*) - COUNT(DISTINCT (order_id, item_id)) FROM fact_sales"
    ).fetchone()[0]
    invalid_measures = connection.execute(
        "SELECT COUNT(*) FROM fact_sales "
        "WHERE ABS(net_sales - (gross_sales - discount_amount)) > 0.0001"
    ).fetchone()[0]
    missing_calendar_days = connection.execute(
        "SELECT DATE_DIFF('day', MIN(full_date), MAX(full_date)) + 1 - COUNT(*) FROM dim_date"
    ).fetchone()[0]
    if duplicate_sales or invalid_measures or missing_calendar_days:
        raise AssertionError(
            "Warehouse validation failed: "
            f"duplicate_sales={duplicate_sales}, invalid_measures={invalid_measures}, "
            f"missing_calendar_days={missing_calendar_days}"
        )

    net_sales = connection.execute("SELECT SUM(net_sales) FROM fact_sales").fetchone()[0]
    return {
        "row_counts": counts,
        "net_sales": float(net_sales),
        "missing_calendar_days": int(missing_calendar_days),
    }

