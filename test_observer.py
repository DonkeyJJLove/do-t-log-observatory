"""Regression checks for prefix isolation, interval coverage and early termination."""
import json
import unittest
import numpy as np
from threadpoolctl import threadpool_limits
from certificate import bounds,bounded
from evaluate import load_model
from observer import lenses, design
from prepare import ROOT


class Checks(unittest.TestCase):
    def setUp(self):
        self.model=load_model(ROOT/"models","hdfs","cycle")

    def test_vote_majority_never_asks_for_ninth_event_after_agreement(self):
        from observer import Observer
        class Fixed(Observer):
            def vote(self,stage,codes,times):
                return np.array([True])
        observed=Fixed({"heads":[]})
        def feed():
            for i in range(8):
                yield i,1
            self.fail("unnecessary read")
        self.assertEqual(observed.stream(feed())["read"],8)

    def test_interval_contains_actual_completions(self):
        rng=np.random.default_rng(180)
        for stop in (4,8,12,16,20,23):
            codes=rng.integers(1,2049,size=(60,24))
            times=np.cumsum(rng.integers(-5,150000,size=(60,24)),axis=1)
            for i,n in enumerate(rng.integers(stop,25,size=len(codes))):
                codes[i,n:]=0
                times[i,n:]=0
            lo,hi=bounds(codes[:,:stop],times[:,:stop],self.model.maps[2])
            x=design(lenses(codes,times),self.model.maps[2]).astype(np.float32)
            self.assertTrue(np.all((lo<=x)&(x<=hi)))

    def test_eof_and_no_overread(self):
        unit=[(100+i,1) for i in range(3)]
        self.assertEqual(self.model.stream(iter(unit))["read"],3)
        v,r,c=bounded(self.model,[iter(unit)])
        self.assertEqual((r[0],bool(c[0])),(3,False))
        with self.assertRaises(ValueError):
            bounded(self.model,[iter(())])

if __name__=="__main__":
    with threadpool_limits(limits=1):
        unittest.main()
