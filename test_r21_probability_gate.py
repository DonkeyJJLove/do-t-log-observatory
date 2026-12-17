import sys
import unittest
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from r21_hdfs_probability_gate import (confusion,matched_random_extension,route,
    oracle_extension_frontier,route_utility,tune_margin,utility_features)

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

    def test_matched_random_extension_is_reproducible_and_forces_disagreements(self):
        y=np.array([0,1,1,0,1,0],dtype=bool)
        p4=np.array([.1,.1,.9,.1,.9,.1]);p8=np.array([.1,.1,.9,.1,.1,.1]);p24=np.array([.1,.9,.9,.9,.9,.1])
        args=(y,p4,p8,p24,np.array([8]*6),np.array([24]*6),.5,2/6)
        first=matched_random_extension(*args,repeats=40,seed=3)
        second=matched_random_extension(*args,repeats=40,seed=3)
        self.assertEqual(first,second)
        self.assertEqual(first["query_share"],2/6)

    def test_utility_gate_uses_early_features_and_always_extends_disagreement(self):
        p4=np.array([.1,.9,.1]);p8=np.array([.1,.1,.1]);p24=np.array([.9,.1,.1])
        x=utility_features(p4,p8,.5)
        self.assertEqual(x.shape,(3,9))
        d,r,q=route_utility(p4,p8,p24,np.array([8]*3),np.array([24,20,16]),.5,np.array([-.1,.5,-.2]),0.)
        self.assertEqual(q.tolist(),[False,True,False])
        self.assertEqual(d.tolist(),[False,False,False])
        self.assertEqual(r.tolist(),[8,20,8])

    def test_oracle_frontier_is_explicitly_label_aware_and_reports_cost(self):
        y=np.array([1,0],dtype=bool)
        p4=np.array([.1,.9]);p8=np.array([.1,.1]);p24=np.array([.9,.1])
        result=oracle_extension_frontier(y,p4,p8,p24,np.array([8,24]),np.array([24,24]),.5,(.5,1.))
        self.assertEqual(result["status"],"LABEL_AWARE_ORACLE_UPPER_BOUND_NOT_DEPLOYABLE")
        self.assertEqual(result["beneficial_agreeing_extensions"],1)
        self.assertEqual(result["no_harm_query_all_beneficial"]["metrics"]["fn"],0)
        self.assertEqual(result["frontier"][0]["queries"],1)

if __name__=="__main__": unittest.main()
