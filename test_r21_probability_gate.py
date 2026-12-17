import sys
import unittest
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from r21_hdfs_probability_gate import (confusion,matched_random_extension,route,
    fit_value_ranker,oracle_extension_frontier,predict_net_value,
    evaluate_ranked_batches,matched_random_batch_control,prefix_context_features,
    rank_value_audit,ranked_gate_frontier,
    route_ranked,route_ranked_batches,route_utility,tune_batch_budget,tune_margin,
    tune_ranked_budget,utility_features)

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

    def test_prefix_context_features_are_bounded_to_eight_events(self):
        tok=np.array([[1,129,257,385,513,641,769,897,1025]])
        tim=np.array([[1000,2000,3000,4000,5000,6000,7000,8000,9000]])
        x=prefix_context_features(tok,tim,np.array([.1]),np.array([.2]),.5,1000)
        self.assertEqual(x.shape,(1,103))
        self.assertEqual(x[0,9:25].sum(),1.)

    def test_rank_value_audit_prioritizes_observed_benefits(self):
        result=rank_value_audit(np.array([.9,.8,.2,.1]),np.array([1,0,-1,0]))
        self.assertEqual(result["top_k"][0]["beneficial"],1)

    def test_net_value_ranker_fits_benefit_and_harm_models(self):
        rng=np.random.default_rng(4)
        x=rng.normal(size=(120,5));gain=np.zeros(120);gain[:10]=1;gain[10:20]=-1
        models=fit_value_ranker(x,gain)
        score=predict_net_value(models,x[:7])
        self.assertEqual(score.shape,(7,))
        self.assertTrue(np.all(np.isfinite(score)))

    def test_ranked_frontier_spends_query_budget_on_high_scores(self):
        y=np.array([0,1,1,0],bool)
        p4=np.array([.1,.1,.9,.1]);p8=np.array([.1,.1,.1,.1]);p24=np.array([.1,.9,.9,.9])
        rows=ranked_gate_frontier(y,p4,p8,p24,np.array([8]*4),np.array([24]*4),.5,np.array([0.,1.,.2,.3]),(.5,1.))
        self.assertEqual(rows[0]["queries"],2)
        self.assertEqual(rows[1]["queries"],4)

    def test_fixed_budget_is_selected_on_validation_and_forces_disagreements(self):
        y=np.array([0,1,1,0,1,0],bool)
        p4=np.array([.1,.1,.9,.1,.1,.1]);p8=np.array([.1,.1,.1,.1,.1,.1]);p24=np.array([.1,.9,.9,.9,.9,.1])
        reads=np.array([8]*6);avail=np.array([24]*6);score=np.array([0.,.9,.2,.3,.8,.1])
        chosen=tune_ranked_budget(y,p4,p8,p24,reads,avail,.5,score)
        self.assertIsNotNone(chosen)
        pred,cost,query=route_ranked(y,p4,p8,p24,reads,avail,.5,score,chosen["budget_share"])
        self.assertTrue(query[2])
        self.assertEqual(int(query.sum()),round(chosen["budget_share"]*len(y)))
        self.assertTrue(np.all(cost>=reads))

    def test_batch_ranker_cannot_select_from_a_later_batch(self):
        p4=np.array([.1,.1,.1,.1]);p8=p4.copy();p24=np.array([.9,.9,.9,.9])
        pred,reads,query,wait=route_ranked_batches(p4,p8,p24,np.array([8]*4),np.array([24]*4),
            .5,np.array([.5,.4,.3,1.]),.5,np.array([1000,2000,10000,11000]),2)
        self.assertEqual(query.tolist(),[True,False,False,True])
        self.assertEqual(wait.tolist(),[1000.,0.,1000.,0.])
        self.assertEqual(reads.tolist(),[24,8,8,24])

    def test_batch_budget_must_pass_gates_at_every_tuned_size(self):
        y=np.array([0,1,1,0,1,0],bool)
        p4=np.array([.1,.1,.9,.1,.1,.1]);p8=np.array([.1]*6);p24=np.where(y,.9,.1)
        result=tune_batch_budget(y,p4,p8,p24,np.array([8]*6),np.array([24]*6),.5,
            np.array([0.,.9,.2,.3,.8,.1]),np.array([1,2,3,4,5,6])*1000,(2,3),np.linspace(.2,1.,9))
        self.assertIsNotNone(result)
        self.assertTrue(all(row["metrics"]["fnr"]<=.10 for row in result["validation_by_batch"]))

    def test_matched_random_batch_control_is_reproducible(self):
        y=np.array([0,1,1,0,1,0],bool);p4=np.array([.1,.1,.9,.1,.1,.1]);p8=np.array([.1]*6);p24=np.where(y,.9,.1)
        args=(y,p4,p8,p24,np.array([8]*6),np.array([24]*6),.5,.5,2)
        a=matched_random_batch_control(*args,repeats=20,seed=5)
        b=matched_random_batch_control(*args,repeats=20,seed=5)
        self.assertEqual(a,b)

if __name__=="__main__": unittest.main()
