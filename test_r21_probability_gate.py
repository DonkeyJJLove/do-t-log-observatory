import sys
import unittest
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from r21_hdfs_probability_gate import confusion,route,tune_margin

class ProbabilityGateTests(unittest.TestCase):
    def test_disagreement_always_requests_full_window_and_uses_actual_cost(self):
        p4=np.array([.1,.9,.1]);p8=np.array([.9,.1,.1]);p24=np.array([.9,.1,.1])
        d,r,q=route(p4,p8,p24,np.array([8,8,8]),np.array([24,13,20]),.5,.0)
        self.assertEqual(q.tolist(),[True,True,False])
        self.assertEqual(d.tolist(),[True,False,False])
        self.assertEqual(r.tolist(),[24,13,8])

    def test_tune_requires_all_preregistered_point_quality_gates(self):
        y=np.array([0,0,1,1,0,1],dtype=bool)
        p4=np.array([.1,.2,.1,.2,.1,.2]);p8=np.array([.1,.2,.1,.2,.1,.2]);p24=y.astype(float)*.8+.1
        selected=tune_margin(y,p4,p8,p24,np.array([8]*6),np.array([24]*6),.5)
        self.assertIsNotNone(selected)
        self.assertLessEqual(selected["metrics"]["fpr"],.03)
        self.assertLessEqual(selected["metrics"]["fnr"],.10)
        self.assertLessEqual(selected["metrics"]["ber"],.10)

    def test_no_tune_solution_is_explicit(self):
        y=np.array([0,0,0,1],dtype=bool)
        p4=np.array([.1,.1,.1,.1]);p8=p4.copy();p24=p4.copy()
        selected=tune_margin(y,p4,p8,p24,np.array([8]*4),np.array([24]*4),.5)
        self.assertIsNone(selected)

if __name__=="__main__": unittest.main()
