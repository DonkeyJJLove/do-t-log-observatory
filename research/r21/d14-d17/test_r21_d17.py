import unittest
import numpy as np
from r21_d17 import *

class RiskTests(unittest.TestCase):
    def test_cohort(self):
        rng=np.random.default_rng(42)
        obs=np.column_stack([rng.integers(1,r,size=90) for r in d.RADICES]);profiles=np.arange(90)%3
        labels=rng.integers(0,2,size=90)
        model=risk_model(obs,profiles,labels)
        for method in METHODS:
            state=np.zeros(90,np.int16);tie=rng.permutation(90)
            for _ in range(8):
                q=allocation(method,model,profiles,state,tie,4000)
                counts=[0]*4
                for s,nonce,ids in q:
                    counts[s]=len(ids)
                    np.testing.assert_equal((state[ids]//d.STRIDES[s])%d.RADICES[s],0)
                    d.state_change(state,ids,s,obs[ids,s])
                self.assertLessEqual(b.projected_payload(counts),4000)
                if not q:break
        self.assertTrue(np.all((model["risk"]>=0)&(model["risk"]<=1)))

if __name__=="__main__":unittest.main()
