import random,unittest
from r21_d26 import Op
from r21_d27 import solve,hybrid,replay,VALID,INVALID,ABSTAIN,is_observation
from test_r21_d26 import exact

class D27Tests(unittest.TestCase):
    def test_equal_deadline_symmetry(self):
        ops=[Op(0,0,9,'write',(1,),'ok'),Op(1,1,6,'write',(1,),'ok'),Op(2,7,8,'read',(),'ok',1),Op(3,10,11,'read',(),'ok',1)]
        for m in ['plain','greedy','canonical']:
            r=solve(ops,m)
            self.assertEqual(r['verdict'],VALID)
            self.assertTrue(replay(ops,r['trace']))
    def test_not_temporarily_idle(self):
        a=Op(0,0,6,'cas',(1,2),'unknown')
        b=Op(1,0,7,'write',(1,),'ok')
        c=Op(2,8,9,'read',(),'ok',2)
        self.assertFalse(is_observation(a))
        self.assertFalse(is_observation(b))
        self.assertTrue(replay([a,b,c],solve([a,b,c])['trace']))
    def test_cap(self):
        o=Op(0,0,1,'write',(1,),'ok')
        self.assertEqual(solve([o],cap=0)['verdict'],ABSTAIN)
    def test_empty(self):
        self.assertEqual(solve([])['verdict'],VALID)
    def test_random_exact_12000(self):
        rng=random.Random(63127)
        valid=0
        for _ in range(12000):
            n=rng.randrange(1,9); points=list(range(2*n));rng.shuffle(points);ops=[]
            for j in range(n):
                s,e=sorted(points[2*j:2*j+2])
                k=rng.choice(['write','read','cas'])
                if k=='write':o=Op(j,s,e,k,(rng.randrange(3),),'ok')
                elif k=='read':o=Op(j,s,e,k,(),rng.choice(['ok','unknown']),rng.choice([None,0,1,2]))
                else:o=Op(j,s,e,k,(rng.randrange(3),rng.randrange(3)),rng.choice(['ok','fail','unknown']))
                ops.append(o)
            expected=VALID if exact(ops) else INVALID;valid+=expected==VALID
            for m in ['plain','greedy','canonical','hybrid']:
                r=hybrid(ops,100000) if m=='hybrid' else solve(ops,m,100000)
                self.assertEqual(r['verdict'],expected,(m,ops,r))
                if expected==VALID:self.assertTrue(replay(ops,r['trace']))
        print('independent exact: 12000 histories, valid',valid,'invalid',12000-valid)
if __name__=='__main__':unittest.main()
