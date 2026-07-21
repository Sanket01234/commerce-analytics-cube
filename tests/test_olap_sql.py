import tempfile
import unittest
from pathlib import Path

import duckdb

from commerce_analytics.warehouse import build_warehouse


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class OlapSqlTests(unittest.TestCase):
    def test_every_olap_query_executes_and_returns_rows(self):
        sql_path = PROJECT_ROOT / "sql" / "03_olap_analysis.sql"
        sql_text = sql_path.read_text(encoding="utf-8")
        required_features = (
            "ROLLUP",
            "CUBE",
            "GROUPING SETS",
            "Top five customers",
            "Product-category",
            "Store performance",
            "Staff performance",
        )
        for feature in required_features:
            self.assertIn(feature.upper(), sql_text.upper())

        statements = [statement.strip() for statement in sql_text.split(";") if statement.strip()]
        self.assertEqual(8, len(statements))

        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "warehouse.duckdb"
            build_warehouse(PROJECT_ROOT / "data" / "raw" / "part1", database)
            connection = duckdb.connect(str(database), read_only=True)
            try:
                row_counts = [len(connection.execute(statement).fetchall()) for statement in statements]
            finally:
                connection.close()

        self.assertTrue(all(row_count > 0 for row_count in row_counts))


if __name__ == "__main__":
    unittest.main()

