import os,secrets,unittest
import r21_d21 as m
class Tests(unittest.TestCase):
    def setUp(self):
        self.key=secrets.token_bytes(32);self.old=m.publish(b"abc");self.new=m.publish(b"abd")
        self.ctx={"scope":"test","generation":1,"nonce":"one","old":m.identity(self.old)}
        self.r=m.receipt(self.old,self.new,b"abc",b"abd","test",1,"one",self.key)
    def tearDown(self):
        os.close(self.old);os.close(self.new)
    def test_seals_and_valid(self):
        self.assertEqual(m.verify(self.old,self.new,self.r,self.ctx,self.key),1)
        self.assertEqual(m.blocked_mutations(self.new),4)
    def test_substitute_even_same_length(self):
        f=m.publish(b"abd")
        try:
            with self.assertRaises(ValueError):m.verify(self.old,f,self.r,self.ctx,self.key)
        finally:os.close(f)
    def test_unsealed_signed_object(self):
        f=m.publish(b"abd",False)
        try:
            body={**self.r["body"],"new":m.identity(f)};r=m.sign(body,self.key)
            with self.assertRaises(ValueError):m.verify(self.old,f,r,self.ctx,self.key)
        finally:os.close(f)
    def test_replay_and_tamper(self):
        for changed in ({"nonce":"two"},{"generation":2},{"scope":"wrong"}):
            with self.assertRaises(ValueError):m.verify(self.old,self.new,self.r,{**self.ctx,**changed},self.key)
        r={**self.r,"body":{**self.r["body"],"net_effect":0}}
        with self.assertRaises(ValueError):m.verify(self.old,self.new,r,self.ctx,self.key)
    def test_truth_requires_trusted_mediator(self):
        # Even a valid MAC + kernel seal does not prove a trusted signer's
        # statement of equality. Explicit falsification of stronger claim.
        lie=m.sign({**self.r["body"],"net_effect":0},self.key)
        self.assertEqual(m.verify(self.old,self.new,lie,self.ctx,self.key),0)
        self.assertNotEqual(m.read_all(self.old),m.read_all(self.new))
if __name__=="__main__":unittest.main()
