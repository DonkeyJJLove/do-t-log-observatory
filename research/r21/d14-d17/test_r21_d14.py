import itertools
import unittest
import numpy as np
from r21_d14 import *

class ReceiptTests(unittest.TestCase):
    def test_roundtrip(self):
        for s in range(4):
            ids=np.array([2,5,7]);vals=[(0,2),(1,2),(2,2)] if s%2 else [(0,1),(1,0),(2,2)]
            key=b"0"*32;nonce=b"1"*16
            raw=make_receipt(s,nonce,ids,vals,key)
            exp=[a+1 if s%2 else 3*a+b+1 for a,b in vals]
            np.testing.assert_array_equal(validate_receipt(raw,s,nonce,ids,key),exp)
            for args in [(raw,s,b"2"*16,ids,key),(raw,s,nonce,ids[::-1],key),(raw,s,nonce,ids,b"3"*32),
                         (raw[:-1]+bytes([raw[-1]^1]),s,nonce,ids,key)]:
                with self.assertRaises(ValueError):validate_receipt(*args)
    def test_scope_and_order(self):
        ids=np.asarray([0,5,4])
        n=b"n"*16
        nonce,out=parse_request(request_bytes(n,ids),6)
        self.assertEqual(n,nonce);np.testing.assert_equal(out,ids)
        with self.assertRaises(ValueError):parse_request(request_bytes(n,[0,0]),6)
        with self.assertRaises(ValueError):parse_request(request_bytes(n,[6]),6)
    def test_exhaustive_soundness_and_monotonicity(self):
        for world in itertools.product((0,1),repeat=3):
            g,e,o=world;label=int(e and not(g and o))
            states=[]
            for s in range(4):
                if s%2==0:
                    states.append([0]+[3*a+b+1 for a,b in itertools.product((g,2),(o,2))])
                else:states.append([0,e+1,3])
            for state in itertools.product(*states):
                d=certificate(state)
                self.assertIn(d,(-1,label))
                idx=sum(a*b for a,b in zip(state,STRIDES))
                self.assertEqual(d,CERT[idx])
                if d>=0:
                    for s in range(4):
                        if state[s]==0:
                            for result in states[s][1:]:
                                new=list(state);new[s]=result
                                self.assertEqual(certificate(new),d)
    def test_conflict(self):
        # two different observed generation values, both same scope
        self.assertEqual(certificate((1,0,4,0)),-2)
    def test_train_policy(self):
        rng=np.random.default_rng(202612171405)
        data=np.column_stack([rng.integers(1,r,size=60) for r in RADICES]);profiles=np.arange(60)%3
        table=compile_policy(data,profiles)
        for profile in range(3):
            for i,state in enumerate(STATES):
                a=table[profile,i]
                if a<0:self.assertTrue(CERT[i]!=-1 or all(state))
                else:self.assertEqual(state[a],0)

if __name__=="__main__":unittest.main()
