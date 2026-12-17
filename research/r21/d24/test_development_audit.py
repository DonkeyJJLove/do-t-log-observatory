import unittest
from pathlib import Path
from development_audit_d19_d24 import analyze
class Tests(unittest.TestCase):
    def test_archival_audit(self):
        base=Path(__file__).resolve().parent.parent
        paths=[]
        for i in range(19,25):
            p=base/f"d{i}"/f"d{i}-full.json"
            paths.append(p if p.exists() else p.with_suffix(".json.gz"))
        r=analyze(paths)
        self.assertEqual(r["full_qualification_passes"],0)
        self.assertEqual(r["status"],"BLOCKED_NO_FINAL_R21_DATA")
        self.assertEqual(len(r["development_findings"]["D20"]),4)
        self.assertTrue(all(x["gain_pp_vs_equally_informed_grouped"]==0 for x in r["development_findings"]["D20"]))
        self.assertAlmostEqual(max(x["gain_pp_vs_readback_collector"] for x in r["development_findings"]["D20"]),23.875)
        for stage in ("D22","D24"):
            self.assertTrue(all(x["equal_quality_gain_pp"]==0 for x in r["development_findings"][stage]))
if __name__=="__main__":unittest.main()
