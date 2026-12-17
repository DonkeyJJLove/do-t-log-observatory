import unittest
import numpy as np
from joint_planner import JointModel

class JointTests(unittest.TestCase):
    def test_exact_weighted_counts_all_masks(self):
        r=np.random.default_rng(42)
        x=r.integers(0,3,size=(600,4));y=r.integers(0,2,size=600)
        a,b=(JointModel(x,y,e) for e in ("grouped_numpy","bitplane"))
        self.assertEqual(a.n,b.n)
        masks=[0,a.full]+[int.from_bytes(r.bytes((a.n+7)//8),"little")&a.full for _ in range(100)]
        for m in masks:self.assertEqual(a.counts_uncached(m),b.counts_uncached(m))
    def test_exact_policies_and_correlations(self):
        r=np.random.default_rng(34)
        for k in (3,5,7):
            x=r.integers(0,3,size=(500,k));y=((x[:,0]==1)&(x[:,1]==0)).astype(int)
            a,b=(JointModel(x,y,e) for e in ("grouped_numpy","bitplane"))
            for budget in (0,1,2,3):
                cost=[1+(j%2) for j in range(k)]
                s=[m.solve(available=(1<<k)-1,budget=budget,costs=cost) for m in (a,b)]
                self.assertEqual(s[0],s[1])
    def test_unknown_branch_fail_closed(self):
        x=np.array([[0,1],[0,1],[1,1],[1,1]])
        y=np.array([0,0,1,1])
        a=JointModel(x,y,"bitplane").solve(available=3,budget=1,costs=[1,1])
        self.assertEqual(a["plan"],("probe",0,(("decision",0),("decision",1),("decision","abstain"))))
    def test_missing_is_explicit_outcome(self):
        x=np.array([[0],[0],[2],[2]])
        y=np.array([0,0,1,1])
        a=JointModel(x,y,"bitplane").solve(available=1,budget=1,costs=[1])
        self.assertEqual(a["plan"][2][2],("decision",1))

class ReuseTests(unittest.TestCase):
    def test_exact_reusable_cross_mask(self):
        from joint_planner import ReusablePlanner
        r=np.random.default_rng(42)
        x=r.integers(0,3,size=(600,6));y=((x[:,0]==1)&(x[:,1]==0)).astype(int)
        for e in ("grouped_numpy","bitplane"):
            m=JointModel(x,y,e);p=ReusablePlanner(m,costs=[1]*6)
            for mask in (63,15,51,63,31):
                for cap in (2,3):
                    a=m.solve(available=mask,budget=cap,costs=[1]*6,allowed_error_pct=10)
                    self.assertEqual(p.solve(mask,cap),{k:a[k] for k in ("value","plan")})
    def test_timeout_never_returns_partial_plan(self):
        from joint_planner import ReusablePlanner,PlanningTimeout
        x=np.array([[0,1],[0,1],[1,1],[1,1]]);y=np.array([0,0,1,1])
        p=ReusablePlanner(JointModel(x,y,"bitplane"),costs=[1,1])
        with self.assertRaises(PlanningTimeout):p.solve(3,2,deadline_ns=0)
        self.assertEqual(p.solve(3,2)["value"],0)


class QuotientTests(unittest.TestCase):
    def test_exact_conditional_partitions(self):
        from joint_planner import ReusablePlanner,QuotientPlanner
        r=np.random.default_rng(42)
        for iteration in range(12):
            x=r.integers(0,3,size=(160,7))
            x[:,3]=x[:,1];x[:,4]=2-x[:,1]
            x[x[:,0]==0,5]=x[x[:,0]==0,2]
            x[:,6]=1
            y=((x[:,0]==1)&(x[:,1]==0)).astype(int)
            costs=[int(v) for v in r.integers(1,4,size=7)]
            m=JointModel(x,y,"bitplane")
            a=ReusablePlanner(m,costs=costs,probe_price=1,loss_scale=10000);b=QuotientPlanner(m,costs=costs,probe_price=1,loss_scale=10000)
            for mask in (127,63,51,43):
                for cap in (2,4,6):
                    self.assertEqual(a.solve(mask,cap),b.solve(mask,cap))
    def test_quotient_preserves_earlier_tie(self):
        from joint_planner import ReusablePlanner,QuotientPlanner
        x=np.array([[0,1,0],[1,0,1]]);y=np.array([0,1])
        for costs in ([2,1,1],[1,2,1],[1,1,1]):
            m=JointModel(x,y,"bitplane")
            a=ReusablePlanner(m,costs=costs,probe_price=1,loss_scale=10000);b=QuotientPlanner(m,costs=costs,probe_price=1,loss_scale=10000)
            self.assertEqual(a.solve(7,2),b.solve(7,2))
if __name__=="__main__":unittest.main()
