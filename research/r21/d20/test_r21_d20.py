from pathlib import Path
import tempfile,unittest
import r21_d20 as m
class Tests(unittest.TestCase):
    def test_exact_cap_and_abstention(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);raw=b"x"*65536;(p/"before-0").write_bytes(raw);(p/"live-0").write_bytes(raw)
            self.assertEqual(m.capped_readback(p,0,32768),(2,32768,2,2))
            self.assertEqual(m.capped_readback(p,0,131072),(0,131072,8,2))
            (p/"live-0").write_bytes(raw[:-1]+b"y")
            self.assertEqual(m.capped_readback(p,0,32768)[0],2)
            self.assertEqual(m.capped_readback(p,0,131072)[0],1)
            (p/"live-0").write_bytes(b"y"+raw[1:])
            self.assertEqual(m.capped_readback(p,0,32768)[0],1)
    def test_size_proof(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);(p/"before-0").write_bytes(b"abc");(p/"live-0").write_bytes(b"abcd")
            self.assertEqual(m.capped_readback(p,0,0),(1,0,0,2))
if __name__=="__main__":unittest.main()
