import tempfile
import unittest
from pathlib import Path

import pandas as pd

from commerce_analytics.cube import (
    ALL,
    ExternalMemoryCube,
    InMemoryBUC,
    VectorizedCube,
    cubes_equal,
    exhaustive_groupby_cube,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PART2 = PROJECT_ROOT / "data" / "raw" / "marketing_campaigns.csv"
DIMENSIONS = ["Subscription_Tier", "Common_Keywords", "Customer_Satisfaction_Post_Refund"]
MEASURE = "Revenue_Generated"


class CubeTests(unittest.TestCase):
    def setUp(self):
        self.sample = pd.DataFrame(
            {
                "A": ["x", "x", "x", "y", "y"],
                "B": ["u", "u", "v", "u", "v"],
                "value": [10.0, 20.0, 30.0, 40.0, 50.0],
            }
        )

    def test_buc_matches_exhaustive_groupby(self):
        actual = InMemoryBUC(["A", "B"], "value", min_support=1).compute(self.sample)
        expected = exhaustive_groupby_cube(self.sample, ["A", "B"], "value", min_support=1)
        self.assertTrue(cubes_equal(actual, expected, ["A", "B"]))
        self.assertEqual(0, int(actual.duplicated(["A", "B"]).sum()))
        self.assertTrue(((actual["A"] != ALL) & (actual["B"] != ALL)).any())

    def test_count_support_is_separate_from_measure(self):
        data = pd.DataFrame({"A": ["rare", "common", "common"], "value": [1_000_000, 1, 1]})
        result = InMemoryBUC(["A"], "value", min_support=2).compute(data)
        self.assertNotIn("rare", set(result["A"]))
        common = result[result["A"] == "common"].iloc[0]
        self.assertEqual(2, common["support_count"])
        self.assertEqual(2.0, common["measure_sum"])

    def test_real_cube_has_all_100_supported_cells(self):
        data = pd.read_csv(PART2)
        result = InMemoryBUC(DIMENSIONS, MEASURE, min_support=100).compute(data)
        reference = VectorizedCube(DIMENSIONS, MEASURE, min_support=100).compute(data)
        self.assertEqual(100, len(result))
        self.assertTrue(cubes_equal(result, reference, DIMENSIONS))
        concrete_satisfaction = set(result["Customer_Satisfaction_Post_Refund"]) - {ALL}
        self.assertEqual({"1", "2", "3", "4"}, concrete_satisfaction)

    def test_external_memory_matches_in_memory(self):
        expected = InMemoryBUC(DIMENSIONS, MEASURE, min_support=100).compute(pd.read_csv(PART2))
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "cube.csv"
            stats = ExternalMemoryCube(
                DIMENSIONS,
                MEASURE,
                min_support=100,
                max_cells_in_memory=10,
            ).compute_to_csv(PART2, output, database_path=Path(directory) / "state.sqlite")
            actual = pd.read_csv(output, dtype={dimension: str for dimension in DIMENSIONS})
        self.assertEqual(10_000, stats["source_rows"])
        self.assertEqual(100, stats["result_cells"])
        self.assertTrue(cubes_equal(expected, actual, DIMENSIONS, atol=1e-4))


if __name__ == "__main__":
    unittest.main()

