import unittest
import itertools
import numpy as np
from r21_d15 import *

class BudgetTests(unittest.TestCase):
    def test_payload_upper(self):
        for counts in itertools.product(range(4),repeat=4):
            sizes=[53+6*k for k in counts if k]
            req=sum(21+4*k for k in counts if k)
            expected=req+sum(sizes)+2*len(d.payload([bytes(sz) for sz in sizes]))+FORWARD_RESERVE if sizes else 0
            self.assertEqual(projected_payload(counts),expected)
    def test_choose(self):
        rng=np.random.default_rng(42)
        actions=rng.integers(-1,4,size=100,dtype=np.int8);score=rng.random(100);tie=rng.permutation(100)
        for cap in (0,100,1000,2000,5000):
            q=choose_queries(actions,score,tie,cap)
            counts=[0]*4;seen=set()
            for s,nonce,ids in q:
                counts[s]=len(ids);self.assertEqual(len(nonce),16)
                for i in ids:
                    self.assertNotIn(i,seen);seen.add(i);self.assertEqual(actions[i],s)
            self.assertLessEqual(projected_payload(counts),cap)
    def test_model(self):
        rng=np.random.default_rng(42)
        obs=np.column_stack([rng.integers(1,r,size=60) for r in d.RADICES]);profiles=np.arange(60)%3
        model=build_model(obs,profiles)
        for i,state in enumerate(d.STATES):
            for p in range(3):
                for a in model["A"][:,p,i]:
                    if a>=0:self.assertEqual(state[a],0)
        self.assertTrue(np.all(np.diff(model["V"],axis=0)<=1e-10))

if __name__=="__main__":unittest.main()
