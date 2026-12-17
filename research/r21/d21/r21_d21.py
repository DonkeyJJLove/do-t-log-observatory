"""D21: kernel-sealed generation-bound publication, not general filesystem observation.
Linux memfd, trusted mediator and same-user separate receiver. Controlled only.
"""
from __future__ import annotations
import argparse,array,errno,fcntl,hashlib,hmac,json,mmap,multiprocessing as mp,os,random,secrets,socket,time
from pathlib import Path
# Linux UAPI values (linux/fcntl.h); Python builds may omit these bindings.
ADD=getattr(fcntl,"F_ADD_SEALS",1033);GET=getattr(fcntl,"F_GET_SEALS",1034)
SEAL=getattr(fcntl,"F_SEAL_SEAL",1);SHRINK=getattr(fcntl,"F_SEAL_SHRINK",2)
GROW=getattr(fcntl,"F_SEAL_GROW",4);WRITE=getattr(fcntl,"F_SEAL_WRITE",8)
REQUIRED=SEAL|SHRINK|GROW|WRITE
def identity(fd):
    st=os.fstat(fd);return [st.st_dev,st.st_ino,st.st_size]
def is_sealed(fd):return fcntl.fcntl(fd,GET)&REQUIRED==REQUIRED
def publish(data,seal=True):
    fd=os.memfd_create("r21-d21",os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING)
    try:
        view=memoryview(data)
        while view:
            n=os.write(fd,view)
            if n<=0:raise OSError("short write")
            view=view[n:]
        if seal:
            fcntl.fcntl(fd,ADD,REQUIRED)
            if not is_sealed(fd):raise RuntimeError("seal failed")
        if identity(fd)[2]!=len(data):raise RuntimeError("size mismatch")
        return fd
    except BaseException:os.close(fd);raise
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def sign(body,key):
    return {"body":body,"mac":hmac.digest(key,canonical(body),"sha256").hex()}
def receipt(old,new,old_data,new_data,scope,generation,nonce,key):
    if not is_sealed(old) or not is_sealed(new):raise ValueError("unsealed")
    if len(old_data)!=identity(old)[2] or len(new_data)!=identity(new)[2]:raise ValueError("length")
    # Trusted mediator owns the exact buffers used in publish(). We do not
    # claim HMAC validates the buffers; a malicious mediator can lie.
    return sign({"scope":scope,"generation":generation,"nonce":nonce,"old":identity(old),"new":identity(new),
                 "net_effect":int(old_data!=new_data)},key)
def verify(old,new,packet,expected,key):
    body=packet["body"]
    if set(packet)!={"body","mac"} or set(body)!={"scope","generation","nonce","old","new","net_effect"}:raise ValueError("schema")
    if not hmac.compare_digest(packet["mac"],hmac.digest(key,canonical(body),"sha256").hex()):raise ValueError("MAC")
    if {k:body[k] for k in ("scope","generation","nonce","old")}!=expected:raise ValueError("context")
    if not is_sealed(old) or not is_sealed(new):raise ValueError("unsealed")
    if body["old"]!=identity(old) or body["new"]!=identity(new):raise ValueError("descriptor substitution")
    if type(body["net_effect"]) is not int or body["net_effect"] not in (0,1):raise ValueError("invalid effect")
    return body["net_effect"]
def send(sock,old,new,packet):
    msg=canonical({"packet":packet})
    sent=sock.sendmsg([msg],[(socket.SOL_SOCKET,socket.SCM_RIGHTS,array.array("i",[old,new]))])
    if sent!=len(msg):raise RuntimeError("short packet")
    return sent
def receive(sock):
    # SOCK_SEQPACKET preserves message boundaries. Expected exactly two FDs.
    fmt=array.array("i");raw,anc,flags,_=sock.recvmsg(8192,socket.CMSG_SPACE(2*fmt.itemsize),socket.MSG_CMSG_CLOEXEC)
    opened=[]
    try:
        for level,ty,data in anc:
            if level==socket.SOL_SOCKET and ty==socket.SCM_RIGHTS:
                a=array.array("i");a.frombytes(data[:len(data)-len(data)%a.itemsize]);opened.extend(a)
        if flags&(socket.MSG_TRUNC|socket.MSG_CTRUNC) or len(opened)!=2:raise ValueError("FD scope")
        msg=json.loads(raw)
        if set(msg)!={"packet"}:raise ValueError("packet fields")
        return opened,msg,len(raw)
    except BaseException:
        for f in opened:os.close(f)
        raise
def blocked_mutations(fd):
    n=identity(fd)[2];blocked=0
    # Harmless attempted mutation of freshly generated scratch memfd only.
    for f in (lambda:os.pwrite(fd,b"X",0),lambda:os.ftruncate(fd,n+1),lambda:os.ftruncate(fd,max(0,n-1)),lambda:mmap.mmap(fd,n,access=mmap.ACCESS_WRITE)):
        try:
            result=f()
            if isinstance(result,mmap.mmap):result.close()
        except OSError as e:
            if e.errno not in (errno.EPERM,errno.EACCES):raise
            blocked+=1
        else:raise RuntimeError("immutable publication mutated or writable map allowed")
    return blocked
def read_all(fd):
    n=identity(fd)[2];chunks=[];off=0
    while off<n:
        data=os.pread(fd,min(65536,n-off),off)
        if not data:raise OSError("unexpected EOF")
        chunks.append(data);off+=len(data)
    return b"".join(chunks)
def worker(sock,key,n,genesis):
    sock.settimeout(30);previous=None;prior=genesis
    try:
        for i in range(n):
            # Receiver, not the sender, chooses the one-time challenge and
            # derives expected previous generation identity.
            nonce=secrets.token_hex(16);sock.send(canonical({"nonce":nonce,"generation":i}))
            t=time.process_time_ns();fds,msg,wire=receive(sock);old,new=fds
            try:
                expected={"scope":"r21-d21","generation":i,"nonce":nonce,"old":prior}
                verdict=verify(old,new,msg["packet"],expected,key);verify_cpu=time.process_time_ns()-t
                blocked=blocked_mutations(new)
                t=time.process_time_ns();a=read_all(old);b=read_all(new);actual=int(a!=b);oracle_cpu=time.process_time_ns()-t
                if actual!=verdict:raise RuntimeError("effect mismatch")
                if previous is not None:os.close(previous)
                previous=os.dup(new);prior=identity(previous)
                sock.send(canonical({"verdict":verdict,"blocked":blocked,"verify_cpu_ns":verify_cpu,"oracle_cpu_ns":oracle_cpu,"oracle_bytes":len(a)+len(b),"packet_bytes":wire}))
            finally:
                os.close(old);os.close(new)
    finally:
        if previous is not None:os.close(previous)
        sock.close()
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--out",type=Path,required=True);parser.add_argument("--n",type=int,default=800);a=parser.parse_args()
    key=secrets.token_bytes(32);s1,s2=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
    s1.settimeout(30);s2.settimeout(30)
    rng=random.Random(202612172101);rows=[]
    old_data=rng.randbytes(65536);old=publish(old_data);genesis=identity(old)
    ctx=mp.get_context("spawn");proc=ctx.Process(target=worker,args=(s2,key,a.n,genesis));proc.start();s2.close()
    try:
        for i in range(a.n):
            pos=rng.randrange(len(old_data))
            # The input proposal never sets the effect bit; the mediator does.
            if i%3==0:new_data=old_data
            elif i%3==1:new_data=old_data[:pos]+bytes([old_data[pos]^1])+old_data[pos+1:]
            else:new_data=rng.randbytes(rng.choice((4096,65536,262144)))
            challenge=json.loads(s1.recv(8192));nonce=challenge["nonce"]
            if challenge["generation"]!=i:raise RuntimeError("challenge generation")
            t=time.process_time_ns();w=time.perf_counter_ns();new=publish(new_data)
            try:
                packet=receipt(old,new,old_data,new_data,"r21-d21",i,nonce,key)
                sent=send(s1,old,new,packet);producer_cpu=time.process_time_ns()-t
                response=json.loads(s1.recv(8192))
                if response["verdict"]!=int(old_data!=new_data) or sent!=response["packet_bytes"]:raise RuntimeError("mismatch")
                rows.append({**response,"id":i,"producer_cpu_ns":producer_cpu,"wall_ns_including_audit":time.perf_counter_ns()-w,"bytes_written":len(new_data)})
                os.close(old);old=os.dup(new);old_data=new_data
            finally:os.close(new)
    finally:
        os.close(old);s1.close();proc.join(10)
        if proc.is_alive():proc.terminate();proc.join()
    if proc.exitcode!=0 or len(rows)!=a.n:raise RuntimeError("consumer failed")
    fields=("blocked","verify_cpu_ns","oracle_cpu_ns","oracle_bytes","packet_bytes","producer_cpu_ns","wall_ns_including_audit","bytes_written")
    result={"study":"R21-D21","status":"CONTROLLED_KERNEL_SEAL_PUBLICATION_NOT_QUALIFICATION","n":a.n,"positive":sum(x["verdict"] for x in rows),"negative":sum(not x["verdict"] for x in rows),"correct":len(rows),"seed":202612172101,"source_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),"totals":{k:sum(r[k] for r in rows) for k in fields},"rows":rows}
    a.out.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="rows"}))
if __name__=="__main__":main()
