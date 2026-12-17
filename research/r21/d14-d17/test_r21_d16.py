import unittest
import tempfile
from pathlib import Path
import numpy as np
from r21_d16 import *

def event(wd,mask,name=b""):
    name=name+b"\0" if name else b""
    name+=b"\0"*((-len(name))%4)
    return EVENT.pack(wd,mask,0,len(name))+name

class EventTests(unittest.TestCase):
    def test_parser(self):
        raw=event(2,IN_MODIFY,b"live")+event(2,IN_CLOSE_WRITE,b"done")
        self.assertEqual(list(decode_events(raw)),[(2,IN_MODIFY,b"live"),(2,IN_CLOSE_WRITE,b"done")])
        with self.assertRaises(ValueError):list(decode_events(raw[:-1]))
    def test_barriers(self):
        c=np.zeros(2,bool);m=c.copy();inv=c.copy()
        raw=event(1,IN_CLOSE_WRITE,b"done")+event(2,IN_MODIFY,b"live")+event(2,IN_CLOSE_WRITE,b"done")
        self.assertFalse(consume(raw,{1:0,2:1},c,m,inv))
        np.testing.assert_equal(c,[True,True]);np.testing.assert_equal(m,[False,True])
        self.assertFalse(consume(event(1,IN_MODIFY,b"live"),{1:0,2:1},c,m,inv))
        self.assertTrue(inv[0])
        self.assertTrue(consume(event(-1,IN_Q_OVERFLOW),{1:0,2:1},c,m,inv))
    def test_real_watcher(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)/"cases"
            cases=fixture(root,10,202612171605,"test")
            cases=[(p,("none","write","replace","rewrite","metadata")[i%5],i!=5,mask) for i,(p,_,_,mask) in enumerate(cases)]
            reset(root,cases);w=Watcher()
            try:
                w.begin(root,len(cases));act(root,cases);proof,r=w.finish()
            finally:w.close()
            self.assertTrue(proof[0]);self.assertFalse(proof[1]);self.assertFalse(proof[2]);self.assertFalse(proof[3])
            self.assertFalse(proof[4]);self.assertFalse(proof[5])
            self.assertFalse(np.any(proof&(ground_truth(root,cases)[:,1]!=0)))

if __name__=="__main__":unittest.main()
