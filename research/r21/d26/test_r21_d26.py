import random, unittest
from functools import lru_cache
from r21_d26 import Op, scan, parse

def exact(ops):
    """Independent exhaustive topological search of small complete histories."""
    prereq=[sum(1<<j for j,a in enumerate(ops) if a.end<b.start) for b in ops]
    full=(1<<len(ops))-1
    @lru_cache(None)
    def visit(mask,state):
        if mask==full:return True
        for j,o in enumerate(ops):
            bit=1<<j
            if mask&bit or prereq[j]&~mask:continue
            if o.kind=='write': next_states=[o.args[0]]
            elif o.kind=='read':
                next_states=[state] if o.status=='unknown' or state==o.output else []
            elif o.status=='unknown':next_states=[o.args[1] if state==o.args[0] else state]
            elif o.status=='ok':next_states=[o.args[1]] if state==o.args[0] else []
            else:next_states=[state] if state!=o.args[0] else []
            if any(visit(mask|bit,s) for s in next_states):return True
        return False
    return visit(0,None)

class TestWitness(unittest.TestCase):
    def test_external_parser(self):
        raw=b'INFO  jepsen.util - 0 :invoke :write 4\nINFO  jepsen.util - 0 :info :write :timed-out\nINFO  jepsen.util - 1 :invoke :read nil\nINFO  jepsen.util - 1 :ok :read 4\n'
        ops,m=parse(raw);self.assertEqual(m['pending'],1);self.assertTrue(exact(ops));self.assertFalse(scan(ops)['contradiction'])
    def test_impossible_read(self):
        ops=[Op(0,0,1,'write',(1,),'ok'),Op(2,2,3,'read',(),'ok',None)]
        self.assertTrue(scan(ops)['contradiction']);self.assertFalse(exact(ops))
    def test_self_exclusion(self):
        ops=[Op(0,0,1,'cas',(2,2),'ok')]
        self.assertFalse(exact(ops));self.assertTrue(scan(ops)['contradiction'])
    def test_random_exact(self):
        rng=random.Random(63126)
        count=valid=reject=0
        for _ in range(6000):
            n=rng.randrange(1,8)
            points=list(range(2*n));rng.shuffle(points)
            ops=[]
            for j in range(n):
                s,e=sorted(points[2*j:2*j+2])
                k=rng.choice(['write','read','cas'])
                if k=='write': o=Op(j,s,e,k,(rng.randrange(3),),'ok')
                elif k=='read':o=Op(j,s,e,k,(),rng.choice(['ok','unknown']),rng.choice([None,0,1,2]))
                else:o=Op(j,s,e,k,(rng.randrange(3),rng.randrange(3)),rng.choice(['ok','fail','unknown']))
                ops.append(o)
            result=[scan(ops,k,False) for k in ('all','distinct','two')]
            ids=[{w['op_id'] for w in r['witnesses']} for r in result]
            self.assertEqual(ids[0],ids[1]);self.assertEqual(ids[1],ids[2])
            is_valid=exact(ops); is_rejected=result[2]['contradiction']
            if is_valid:self.assertFalse(is_rejected,ops)
            count+=1;valid+=is_valid;reject+=is_rejected
        print(f'random_exact: {count} histories, {valid} linearizable, {reject} sound rejections')
if __name__=='__main__':unittest.main()
