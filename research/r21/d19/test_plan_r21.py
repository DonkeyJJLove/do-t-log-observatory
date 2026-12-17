import unittest,math
from scipy.stats import binom
from plan_r21 import max_errors,quality,marginal
class PlanningTests(unittest.TestCase):
    def test_exact_zero_event_thresholds(self):
        for limit,n in ((.01,459),(.03,152),(.10,44)):
            self.assertEqual(max_errors(n-1,limit),-1)
            self.assertEqual(max_errors(n,limit),0)
    def test_zero_allowed(self):
        self.assertAlmostEqual(marginal(600,.01,.003)["pass_probability"],.997**600)
    def test_exact_pair_small_enum(self):
        n=20;plus=.45;minus=.10;expected=0
        for a in range(n+1):
            for b in range(n-a+1):
                if a-b>=math.ceil(.1*n) and binom.sf(a-1,a+b,.5)<=.01:
                    expected+=math.comb(n,a)*math.comb(n-a,b)*plus**a*minus**b*(1-plus-minus)**(n-a-b)
        self.assertAlmostEqual(quality(n,plus,minus),expected,places=13)
if __name__=="__main__":unittest.main()
