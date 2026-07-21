import unittest
from pathlib import Path

import pandas as pd

from commerce_analytics.profiles import recurring_profiles


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class ProfileTests(unittest.TestCase):
    def test_profiles_are_supported_and_auditable(self):
        data = pd.read_csv(PROJECT_ROOT / "data" / "raw" / "marketing_campaigns.csv")
        profiles, thresholds = recurring_profiles(data)
        self.assertFalse(profiles.empty)
        self.assertEqual(18, len(profiles))
        self.assertTrue((profiles["support"] >= 0.005).all())
        self.assertTrue((profiles["support_count"] >= 50).all())
        self.assertIn("Budget", thresholds)
        self.assertIn("lift_vs_independence", profiles.columns)
        self.assertLessEqual(profiles["support"].max(), 0.01)


if __name__ == "__main__":
    unittest.main()
