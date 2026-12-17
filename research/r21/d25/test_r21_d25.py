import itertools,tempfile,unittest
from pathlib import Path
import numpy as np
import r21_d25 as m
class Tests(unittest.TestCase):
    def test_exact_certificates_exhaustive_worlds(self):
        for w in m.WORLDS:
            code=np.array([1+3*w[a]+w[b] for a,b in m.PAIRS])
            self.assertEqual(m.CERT[code@m.STRIDES],m.violation(w))
        # P & !C alone proves violation; E=0 and P=0 proves safety.
        self.assertEqual(m.CERT[(1+3*1+0)*m.STRIDES[2]],1)
        self.assertEqual(m.CERT[(1+3*2+0)*m.STRIDES[1]+(1+3*0+2)*m.STRIDES[2]],0)
    def test_conflict(self):
        # A=0 in source 0, A=1 in source 3.
        i=(1+3*0+2)*m.STRIDES[0]+(1+3*1+2)*m.STRIDES[3];self.assertEqual(m.CERT[i],-2)
    def test_histogram_exact(self):
        a=np.array([[1,2,3,4,5],[1,2,3,4,6],[9,9,9,9,9]])
        h=m.histogram(a)
        self.assertEqual(h[0],3);self.assertEqual(h[m.STRIDES[0]],2)
        self.assertEqual(h[np.array([1,0,3,0,0])@m.STRIDES],2)
        self.assertEqual(h[a[0]@m.STRIDES],1)
    def test_actual_sql_oracle(self):
        with tempfile.TemporaryDirectory() as t:
            path,profiles,truth,faults=m.fixture(Path(t)/"db",64,10,"nominal")
            import sqlite3
            db=sqlite3.connect(path)
            try:
                for i,y in enumerate(truth):
                    codes=np.array([1+3*a+b for a,b in (db.execute(q,(i,)).fetchone() for q in m.QUERY)])
                    self.assertEqual(m.CERT[codes@m.STRIDES],y)
            finally:db.close()
if __name__=="__main__":unittest.main()
