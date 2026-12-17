"""D23: controlled process-separated sealed-input mediator.
Only creates temporary anonymous objects and own subprocesses; no native host
configuration changes. Not a complete OS security boundary or independent arbiter.
"""
from __future__ import annotations
import argparse,ctypes,errno,hashlib,hmac,json,multiprocessing as mp,os,random,secrets,socket,struct,time
from pathlib import Path
import r21_d21 as k
import r21_d22 as b
PROPOSAL=struct.Struct("!4sQ")
RESULT=struct.Struct("!BQ")
PR_SET_DUMPABLE=4
PR_GET_DUMPABLE=3
def nondumpable():
    libc=ctypes.CDLL(None,use_errno=True)
    if libc.prctl(PR_SET_DUMPABLE,0,0,0,0)!=0 or libc.prctl(PR_GET_DUMPABLE,0,0,0,0)!=0:
        raise OSError(ctypes.get_errno(),"PR_SET_DUMPABLE")
def check_proposal(raw,fd,expected):
    if len(raw)!=PROPOSAL.size or PROPOSAL.unpack(raw)!=(b"PROP",expected):raise ValueError("proposal context")
    if not k.is_sealed(fd):raise ValueError("unsealed proposal")
    size=k.identity(fd)[2]
    if not 0<size<=1048576:raise ValueError("proposal length")
    return k.read_all(fd)
def verifier(sock,key,n,ready):
    nondumpable();sock.settimeout(30);prior_fd=None
    try:
        ready.send(os.getpid())
        raw,fds=b.receive(sock,1);prior_fd=fds[0]
        if raw!=b"GENESIS" or not k.is_sealed(prior_fd):raise ValueError("genesis")
        prior=k.identity(prior_fd);sock.send(b"READY");digest=hashlib.sha256();checked=0;reads=0
        for i in range(n):
            nonce=secrets.token_bytes(16);sock.send(b.CHALLENGE.pack(i,nonce))
            packet,fds=b.receive(sock,1);new=fds[0]
            try:
                if not k.is_sealed(new):raise ValueError("seal")
                cur=k.identity(new);verdict=b.decode("binary",packet,i,nonce,prior,cur,key,True)
                a=k.read_all(prior_fd);data=k.read_all(new);reads+=len(a)+len(data);actual=int(a!=data)
                if verdict!=actual:raise RuntimeError("false source assertion")
                checked+=1;digest.update(bytes([verdict]))
                os.close(prior_fd);prior_fd=os.dup(new);prior=cur
                sock.send(b.ACK.pack(verdict))
            finally:os.close(new)
        ready.send({"checked":checked,"oracle_bytes":reads,"decisions_sha256":digest.hexdigest()})
    finally:
        if prior_fd is not None:os.close(prior_fd)
        sock.close();ready.close()
def mediator(actor,observer,key,n,ready):
    nondumpable();actor.settimeout(30);observer.settimeout(30);old_data=b"G"*65536;old=k.publish(old_data)
    try:
        ready.send(os.getpid());b.transfer(observer,b"GENESIS",[old])
        if observer.recv(16)!=b"READY":raise RuntimeError("genesis")
        accepted=rejected=0;cpu=0;read_bytes=0;signed=0;digest=hashlib.sha256()
        while accepted<n:
            raw,fds=b.receive(actor,1);new=fds[0]
            try:
                t=time.process_time_ns()
                try:data=check_proposal(raw,new,accepted)
                except (ValueError,OSError):
                    rejected+=1;actor.send(RESULT.pack(0,accepted));continue
                gen,nonce=b.CHALLENGE.unpack(observer.recv(b.CHALLENGE.size))
                if gen!=accepted:raise ValueError("verifier generation")
                effect=int(old_data!=data)
                packet=b.encode("binary",gen,nonce,k.identity(old),k.identity(new),effect,key)
                b.transfer(observer,packet,[new]);signed+=1
                ack=b.ACK.unpack(observer.recv(b.ACK.size))[0]
                if ack!=effect:raise RuntimeError("observer mismatch")
                cpu+=time.process_time_ns()-t;read_bytes+=len(data);digest.update(bytes([effect]))
                os.close(old);old=os.dup(new);old_data=data;accepted+=1
                actor.send(RESULT.pack(1,accepted))
            finally:os.close(new)
        ready.send({"accepted":accepted,"rejected":rejected,"signed":signed,"source_read_bytes":read_bytes,"mediator_cpu_ns":cpu,"decisions_sha256":digest.hexdigest()})
    finally:os.close(old);actor.close();observer.close();ready.close()
def probe(pid):
    # Permission probe for only the two freshly created test processes.
    # Never read memory contents, names or descriptor targets.
    result={}
    for name in ("mem","fd"):
        try:
            fd=os.open("/proc/"+str(pid)+"/"+name,os.O_RDONLY|(os.O_DIRECTORY if name=="fd" else 0))
            os.close(fd);result[name]="OPENED"
        except OSError as e:result[name]="DENIED" if e.errno in (errno.EPERM,errno.EACCES) else f"ERROR_{e.errno}"
    return result
def actor(sock,n,pids,report):
    sock.settimeout(30);rng=random.Random(202612172301);old=b"G"*65536;rejected=0;accepted=0
    d={label:probe(pid) for label,pid in pids.items()}
    for i in range(n):
        data=b.proposal(rng,old,i,"small")
        valid=k.publish(data)
        try:
            # Raw bytes protocol does not accept a producer's assertion of
            # effect. Test stale generation, extra claimed effect, and
            # missing kernel seal; each must produce no signed successor.
            bads=[(PROPOSAL.pack(b"PROP",i+1),valid),
                  (PROPOSAL.pack(b"PROP",i)+b"\x00",valid)]
            unsealed=k.publish(data,False);bads.append((PROPOSAL.pack(b"PROP",i),unsealed))
            try:
                for raw,fd in bads:
                    b.transfer(sock,raw,[fd]);status,g=RESULT.unpack(sock.recv(RESULT.size))
                    if (status,g)!=(0,i):raise RuntimeError("bad proposal accepted")
                    rejected+=1
            finally:os.close(unsealed)
            b.transfer(sock,PROPOSAL.pack(b"PROP",i),[valid])
            status,g=RESULT.unpack(sock.recv(RESULT.size))
            if (status,g)!=(1,i+1):raise RuntimeError("good proposal rejected")
            accepted+=1;old=data
        finally:os.close(valid)
    report.send({"accepted":accepted,"rejected":rejected,"permission_probes":d,"uid":os.getuid()});report.close();sock.close()
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--out",type=Path,required=True);parser.add_argument("--n",type=int,default=800);a=parser.parse_args()
    # Temporary harness process also holds the secret; prevent same-user
    # ordinary ptrace-mode inspection of it. Not a privilege claim.
    nondumpable();ctx=mp.get_context("spawn")
    s1,s2=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET);s3,s4=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
    rp1,rp2=ctx.Pipe(False);mp1,mp2=ctx.Pipe(False);ap1,ap2=ctx.Pipe(False)
    key=secrets.token_bytes(32);v=ctx.Process(target=verifier,args=(s4,key,a.n,rp2));m=ctx.Process(target=mediator,args=(s2,s3,key,a.n,mp2))
    t=time.perf_counter_ns();v.start();m.start();s2.close();s3.close();s4.close();rp2.close();mp2.close()
    if not rp1.poll(20) or not mp1.poll(20):raise TimeoutError("ready")
    pids={"verifier":rp1.recv(),"mediator":mp1.recv(),"harness":os.getpid()}
    # Spawn gets only socket, n, PIDs and reporting pipe, not key.
    u=ctx.Process(target=actor,args=(s1,a.n,pids,ap2));u.start();s1.close();ap2.close()
    try:
        if not ap1.poll(120) or not mp1.poll(120) or not rp1.poll(120):raise TimeoutError("result")
        ar=ap1.recv();mr=mp1.recv();vr=rp1.recv()
    finally:
        for proc in (u,m,v):
            proc.join(5)
            if proc.is_alive():proc.terminate();proc.join()
    if any(p.exitcode!=0 for p in (u,m,v)):raise RuntimeError("process exit")
    if ar["accepted"]!=a.n or ar["rejected"]!=3*a.n or mr["accepted"]!=a.n or mr["rejected"]!=3*a.n or mr["signed"]!=a.n or vr["checked"]!=a.n or mr["decisions_sha256"]!=vr["decisions_sha256"]:raise RuntimeError("audit")
    result={"study":"R21-D23","status":"CONTROLLED_SEPARATE_PROCESS_MEDIATOR_NOT_R21_QUALIFICATION","n":a.n,"seed":202612172301,
            "source_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),"d22_sha256":hashlib.sha256(Path(b.__file__).read_bytes()).hexdigest(),
            "actor":ar,"mediator":mr,"verifier":vr,"wall_ns_including_audit_and_rejections":time.perf_counter_ns()-t,
            "all_permission_probes_denied":all(vv=="DENIED" for d in ar["permission_probes"].values() for vv in d.values())}
    a.out.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n");print(json.dumps(result))
if __name__=="__main__":main()
