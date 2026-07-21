import unittest

import pandas as pd

from commerce_analytics.benchmark import run_benchmark


class BenchmarkTests(unittest.TestCase):
    def test_protocol_rejects_too_few_runs_or_rows(self):
        data = pd.DataFrame({"A": ["x", "y"], "value": [1.0, 2.0]})
        with self.assertRaises(ValueError):
            run_benchmark(data, ["A"], "value", runs=9, target_rows=100_000)
        with self.assertRaises(ValueError):
            run_benchmark(data, ["A"], "value", runs=10, target_rows=99_999)


if __name__ == "__main__":
    unittest.main()

