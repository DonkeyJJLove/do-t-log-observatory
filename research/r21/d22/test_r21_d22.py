import os,secrets,unittest,socket
import r21_d22 as m
class Tests(unittest.TestCase):
    def setUp(self):
        self.key=secrets.token_bytes(32);self.nonce=secrets.token_bytes(16);self.prior=[1,2,3];self.new=[1,4,3]
    def test_roundtrip(self):
        for codec in ("json","binary"):
            for e in (0,1,2):
                r=m.encode(codec,2,self.nonce,self.prior,self.new,e,self.key)
                self.assertEqual(m.decode(codec,r,2,self.nonce,self.prior,self.new,self.key,e!=2),e)
    def test_context_and_mutation(self):
        for codec in ("json","binary"):
            r=m.encode(codec,2,self.nonce,self.prior,self.new,1,self.key)
            with self.assertRaises(ValueError):m.decode(codec,r,3,self.nonce,self.prior,self.new,self.key)
            with self.assertRaises(ValueError):m.decode(codec,r,2,b'X'*16,self.prior,self.new,self.key)
            with self.assertRaises(ValueError):m.decode(codec,r,2,self.nonce,self.prior,[1,5,3],self.key)
            with self.assertRaises(ValueError):m.decode(codec,r,2,self.nonce,self.prior,self.new,self.key,False)
        r=m.encode("binary",2,self.nonce,self.prior,self.new,1,self.key)
        with self.assertRaises(ValueError):m.decode("binary",r[:-1]+bytes([r[-1]^1]),2,self.nonce,self.prior,self.new,self.key)
        with self.assertRaises(ValueError):m.decode("binary",r[:-1],2,self.nonce,self.prior,self.new,self.key)
    def test_chunk_exact(self):
        a=m.k.publish(b'a'*65536);b=m.k.publish(b'a'*65535+b'b');c=m.k.publish(b'x')
        try:
            self.assertEqual(m.chunk_compare(a,b,m.k.identity(a),m.k.identity(b)),(1,131072))
            self.assertEqual(m.chunk_compare(a,a,m.k.identity(a),m.k.identity(a)),(0,131072))
            self.assertEqual(m.chunk_compare(a,c,m.k.identity(a),m.k.identity(c)),(1,0))
        finally:
            for fd in (a,b,c):os.close(fd)
    def test_real_descriptor_transfer(self):
        s,t=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET);a=m.k.publish(b'abc')
        try:
            m.transfer(s,b'payload',[a]);raw,fds=m.receive(t,1)
            try:self.assertEqual(raw,b'payload');self.assertEqual(m.k.identity(a),m.k.identity(fds[0]));self.assertTrue(m.k.is_sealed(fds[0]))
            finally:os.close(fds[0])
        finally:s.close();t.close();os.close(a)
if __name__=="__main__":unittest.main()
