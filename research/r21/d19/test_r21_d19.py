import tempfile,unittest
from pathlib import Path
import r21_d19 as m
class Tests(unittest.TestCase):
    def test_exact_effect_each_operation(self):
        for action in ("noop","metadata","rewrite","write","replace","restore","resize"):
            with tempfile.TemporaryDirectory() as t:
                root=Path(t);raw=b"x"*40000
                (root/"before-0").write_bytes(raw);(root/"live-0").write_bytes(raw)
                e,_=m.operate(root,0,action,32000,True)
                self.assertEqual(e,int(action in ("write","replace","resize")))
                for method in ("hash","exact","chunk"):self.assertEqual(m.readback(root,0,method)[0],e)
    def test_chunk_late_and_early(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);raw=b"x"*65536;(p/"before-0").write_bytes(raw)
            (p/"live-0").write_bytes(b"y"+raw[1:]);self.assertEqual(m.readback(p,0,"chunk")[:2],(1,32768))
            (p/"live-0").write_bytes(raw[:-1]+b"y");self.assertEqual(m.readback(p,0,"chunk")[:2],(1,131072))
    def test_counterexample_outside_exclusive_boundary(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);raw=b"x"*65536;(p/"before-0").write_bytes(raw);(p/"live-0").write_bytes(raw)
            receipt,_=m.operate(p,0,"noop",0,True)
            # Demonstrate limitation deliberately; signed in-band claim
            # cannot certify a later unmediated write in the scratch fixture.
            (p/"live-0").write_bytes(b"y"+raw[1:])
            self.assertEqual(receipt,0);self.assertEqual(m.readback(p,0,"exact")[0],1)
if __name__=="__main__":unittest.main()
