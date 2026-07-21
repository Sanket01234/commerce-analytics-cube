import tempfile
import unittest
from pathlib import Path

import duckdb

from commerce_analytics.warehouse import build_warehouse


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class WarehouseTests(unittest.TestCase):
    def test_star_schema_load_and_integrity(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "warehouse.duckdb"
            summary = build_warehouse(PROJECT_ROOT / "data" / "raw" / "part1", database)
            connection = duckdb.connect(str(database), read_only=True)
            try:
                sales_count = connection.execute("SELECT COUNT(*) FROM fact_sales").fetchone()[0]
                inventory_count = connection.execute(
                    "SELECT COUNT(*) FROM fact_inventory_snapshot"
                ).fetchone()[0]
                date_gaps = connection.execute(
                    "SELECT DATE_DIFF('day', MIN(full_date), MAX(full_date)) + 1 - COUNT(*) FROM dim_date"
                ).fetchone()[0]
                product_columns = {
                    row[1] for row in connection.execute("PRAGMA table_info('dim_product')").fetchall()
                }
                fact_columns = {
                    row[1] for row in connection.execute("PRAGMA table_info('fact_sales')").fetchall()
                }
            finally:
                connection.close()

        self.assertEqual(4_722, sales_count)
        self.assertEqual(939, inventory_count)
        self.assertEqual(0, date_gaps)
        self.assertIn("brand_name", product_columns)
        self.assertIn("category_name", product_columns)
        self.assertTrue(
            {"customer_key", "product_key", "store_key", "staff_key", "order_date_key"}
            <= fact_columns
        )
        self.assertEqual(0, summary["missing_calendar_days"])


if __name__ == "__main__":
    unittest.main()

