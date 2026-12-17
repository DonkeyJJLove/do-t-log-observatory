import os,unittest
import r21_d23 as m
class Tests(unittest.TestCase):
    def test_proposal_validation(self):
        f=m.k.publish(b"abc");u=m.k.publish(b"abc",False);z=m.k.publish(b"")
        try:
            self.assertEqual(m.check_proposal(m.PROPOSAL.pack(b"PROP",1),f,1),b"abc")
            for raw,fd in [(m.PROPOSAL.pack(b"PROP",2),f),(m.PROPOSAL.pack(b"PROP",1)+b"x",f),(m.PROPOSAL.pack(b"PROP",1),u),(m.PROPOSAL.pack(b"PROP",1),z)]:
                with self.assertRaises(ValueError):m.check_proposal(raw,fd,1)
        finally:
            for x in (f,u,z):os.close(x)
if __name__=="__main__":unittest.main()
