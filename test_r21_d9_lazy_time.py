import unittest
import numpy as np
from observer import lenses
from r21_d9_lazy_time import TimeLazyEngine

class TestTimeFeatures(unittest.TestCase):
    def test_exact_gap_boundaries_and_partial_reads(self):
        r=np.random.default_rng(42)
        sizes=r.integers(0,25,512)
        token=r.integers(1,256,(512,24),dtype=np.int16)
        token[np.arange(24)[None,:]>=sizes[:,None]]=0
        bounds=np.array([-5,0,1,2,9,10,11,99,100,101,999,1000,1001,9999,10000,10001,59999,60000,60001,599999,600000,600001,90000000])
        times=np.cumsum(r.choice(bounds,size=token.shape),axis=1,dtype=np.int64)
        _,b,_=lenses(token,times)
        engine=TimeLazyEngine(None,token,times)
        engine.get_b(np.arange(0,512,3))
        for col in range(11):
            idx=r.permutation(len(token))
            np.testing.assert_array_equal(engine.feature(48+col,idx[:256]),b[idx[:256],col].astype(np.float32))
            np.testing.assert_array_equal(engine.feature(48+col,idx),b[idx,col].astype(np.float32))
if __name__=="__main__":unittest.main()
