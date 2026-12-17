import tempfile,unittest
from pathlib import Path
import numpy as np
from r21_d18 import *
def event(wd,mask,name=b""):
    name=name+b"\0" if name else b"";name+=b"\0"*((-len(name))%4)
    return k.EVENT.pack(wd,mask,0,len(name))+name
class WatchTests(unittest.TestCase):
    def test_scope_and_order(self):
        c=np.zeros(2,bool);m=c.copy();inv=c.copy();nonce=b"x"*16;prefix=b"done-"+nonce.hex().encode()+b"-"
        raw=event(7,k.IN_CLOSE_WRITE,prefix+b"2")+event(7,k.IN_MODIFY,b"live-2")+event(7,k.IN_CLOSE_WRITE,prefix+b"3")
        self.assertFalse(consume(raw,7,nonce,{2:0,3:1},c,m,inv))
        np.testing.assert_equal(c,[True,True]);np.testing.assert_equal(m,[True,False]);np.testing.assert_equal(inv,[True,False])
        self.assertTrue(consume(event(7,k.IN_MODIFY,b"live-9"),7,nonce,{2:0,3:1},c,m,inv))
        self.assertTrue(consume(event(-1,k.IN_Q_OVERFLOW),7,nonce,{2:0,3:1},c,m,inv))
        self.assertTrue(consume(event(7,k.IN_CLOSE_WRITE,b"done-wrong-2"),7,nonce,{2:0,3:1},c,m,inv))
    def test_actual_persistent_watch(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)/"cases";cases=fixture(root,10,202612171805,"test")
            cases=[(p,("none","write","replace","rewrite","metadata")[i%5],i!=5,mask) for i,(p,_,_,mask) in enumerate(cases)]
            watcher=Watcher()
            try:
                watcher.open(root)
                for ids in (list(range(5)),list(range(5,10))):
                    nonce=secrets.token_bytes(16);watcher.begin(ids,nonce);act(root,cases,ids,nonce)
                    raw,n,bad=watcher.finish()
                    self.assertFalse(bad)
                    codes=d.validate_receipt(raw,0,nonce,np.asarray(ids),watcher.key)-1
                    proof=(codes//3==1)&(codes%3==0)
                    np.testing.assert_array_equal(proof,[True,False,False,False,False] if ids[0]==0 else [False]*5)
                self.assertEqual(watcher.close(),(0,False))
            finally:watcher.stop()
    def test_idle_poison(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)/"cases";cases=fixture(root,2,202612171806,"test")
            watcher=Watcher()
            try:
                watcher.open(root);(root/"live-1").write_bytes(b"unexpected")
                ids=[0];nonce=secrets.token_bytes(16);watcher.begin(ids,nonce)
                (root/f"done-{nonce.hex()}-0").write_bytes(b"finished")
                raw,n,bad=watcher.finish();self.assertTrue(bad)
                codes=d.validate_receipt(raw,0,nonce,np.asarray(ids),watcher.key)-1
                self.assertFalse(np.any(codes//3==1))
                watcher.close()
            finally:watcher.stop()
if __name__=="__main__":unittest.main()
