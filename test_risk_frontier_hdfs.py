import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from risk_frontier_hdfs import analyze

class HdfsRiskFrontierTests(unittest.TestCase):
    def test_published_hdfs_test_strata_reproduce_tradeoff(self):
        result = analyze(ROOT / "evidence")
        self.assertEqual(result["units"], 14312)
        self.assertEqual(result["reads"], {"l1": 117591, "full": 219037, "saved_by_l1": 101446})
        quiet = result["quiet_stratum"]
        self.assertEqual((quiet["n"], quiet["positive_labels"], quiet["negative_labels"], quiet["v24_false_positives"]), (13718, 59, 13659, 82))
        self.assertEqual(result["published_policy_metrics_recomputed"]["l1_disagreement_route"]["fn"], 59)
        self.assertEqual(result["published_policy_metrics_recomputed"]["v24"]["fn"], 0)
        self.assertAlmostEqual(result["random_extension_sensitivity_analysis"][0]["expected_fnr"], 59 * .37 / 221)

if __name__ == "__main__":
    unittest.main()
