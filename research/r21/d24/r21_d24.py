"""D24: three-process end-to-end controlled audited publication, Linux only.
Compare exact source bit, already-mandatory SHA256 digest, and strong readback.
Neither synthetic chain nor same-user separation is independent R21 evidence.
"""
from __future__ import annotations
import argparse,hashlib,json,multiprocessing as mp,os,random,resource,secrets,socket,statistics,time
from pathlib import Path
import r21_d21 as k
import r21_d22 as b
import r21_d23 as p
ARMS=("exact_inline","digest_inline","chunk_readback","cached_readback")
SEEDS={"small":202612172401,"large":202612172402}

def verifier(sock,key,n,arm,report):
    p.nondumpable();sock.settimeout(30);prior_fd=None
    try:
        raw,fds=b.receive(sock,1);prior_fd=fds[0]
        if raw!=b"GENESIS" or not k.is_sealed(prior_fd):raise ValueError("genesis")
        prior=k.identity(prior_fd);cache=k.read_all(prior_fd) if arm=="cached_readback" else None
        sock.send(b"READY");digest=hashlib.sha256();read_bytes=0;t=time.process_time_ns()
        for i in range(n):
            nonce=secrets.token_bytes(16);sock.send(b.CHALLENGE.pack(i,nonce))
            packet,fds=b.receive(sock,1);new=fds[0]
            try:
                if not k.is_sealed(new):raise ValueError("seal")
                cur=k.identity(new);source=arm.endswith("_inline");e=b.decode("binary",packet,i,nonce,prior,cur,key,source)
                if arm=="chunk_readback":e,used=b.chunk_compare(prior_fd,new,prior,cur);read_bytes+=used
                elif arm=="cached_readback":
                    data,used=b.exact(new);read_bytes+=used;e=int(cache!=data);cache=data
                digest.update(bytes([e]));os.close(prior_fd);prior_fd=os.dup(new);prior=cur;sock.send(b.ACK.pack(e))
            finally:os.close(new)
        report.send({"verifier_cpu_ns":time.process_time_ns()-t,"verifier_read_bytes":read_bytes,"receiver_peak_rss_kib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,"decisions_sha256":digest.hexdigest()})
    finally:
        if prior_fd is not None:os.close(prior_fd)
        sock.close();report.close()
def mediator(actor,observer,key,n,arm,initial,report):
    p.nondumpable();actor.settimeout(30);observer.settimeout(30);old_data=initial;old=k.publish(old_data)
    # This particular workload requires the full SHA-256 content digest for
    # every publication, common across all arms. Not a generic system claim.
    old_hash=hashlib.sha256(old_data).digest();audit=hashlib.sha256();read_bytes=receipt_bytes=0
    try:
        b.transfer(observer,b"GENESIS",[old])
        if observer.recv(16)!=b"READY":raise RuntimeError("genesis")
        actor.send(b"READY");t=time.process_time_ns()
        for i in range(n):
            raw,fds=b.receive(actor,1);new=fds[0]
            try:
                data=p.check_proposal(raw,new,i);read_bytes+=len(data)
                sha=hashlib.sha256(data).digest();audit.update(sha)
                gen,nonce=b.CHALLENGE.unpack(observer.recv(b.CHALLENGE.size))
                if gen!=i:raise ValueError("generation")
                e=int(old_data!=data) if arm=="exact_inline" else int(old_hash!=sha) if arm=="digest_inline" else 2
                packet=b.encode("binary",gen,nonce,k.identity(old),k.identity(new),e,key)
                b.transfer(observer,packet,[new]);receipt_bytes+=len(packet)
                outcome=b.ACK.unpack(observer.recv(b.ACK.size))[0]
                actor.send(b.ACK.pack(outcome))
                os.close(old);old=os.dup(new);old_data=data;old_hash=sha
            finally:os.close(new)
        report.send({"mediator_cpu_ns":time.process_time_ns()-t,"mediator_read_bytes":read_bytes,"receipt_bytes":receipt_bytes,"mediator_peak_rss_kib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,"audit_digest_sha256":audit.hexdigest()})
    finally:os.close(old);actor.close();observer.close();report.close()
def actor(sock,n,regime,initial,report):
    sock.settimeout(30);rng=random.Random(SEEDS[regime]);old=initial;old_fd=k.publish(old)
    try:
        if sock.recv(16)!=b"READY":raise RuntimeError("setup")
        cpu=wall=bytes_written=oracle_bytes=0;lat=[];digest=hashlib.sha256();audit=hashlib.sha256()
        for i in range(n):
            data=b.proposal(rng,old,i,regime)
            t=time.process_time_ns();w=time.perf_counter_ns();new=k.publish(data)
            try:
                b.transfer(sock,p.PROPOSAL.pack(b"PROP",i),[new]);e=b.ACK.unpack(sock.recv(b.ACK.size))[0]
                elapsed=time.perf_counter_ns()-w;cpu+=time.process_time_ns()-t;wall+=elapsed;lat.append(elapsed);bytes_written+=len(data)
                # Independent implementation, outside measured actor CPU and
                # receipt critical path. No external adjudicator / independence.
                x=k.read_all(old_fd);y=k.read_all(new);oracle_bytes+=len(x)+len(y)
                if e!=int(x!=y) or y!=data:raise RuntimeError("wrong effect")
                digest.update(bytes([e]));audit.update(hashlib.sha256(y).digest())
                os.close(old_fd);old_fd=os.dup(new);old=data
            finally:os.close(new)
        report.send({"actor_cpu_ns":cpu,"wall_ns":wall,"p99_wall_ns":sorted(lat)[min(n-1,int(.99*n))],"actor_write_bytes":bytes_written,
            "oracle_read_bytes":oracle_bytes,"actor_peak_rss_kib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,"decisions_sha256":digest.hexdigest(),"audit_digest_sha256":audit.hexdigest(),"correct":n})
    finally:os.close(old_fd);sock.close();report.close()
def run(arm,regime,n):
    # This harness is also a trusted party holding the key and startup state.
    p.nondumpable();ctx=mp.get_context("spawn")
    s1,s2=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET);s3,s4=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
    ap,ac=ctx.Pipe(False);mp1,mc=ctx.Pipe(False);vp,vc=ctx.Pipe(False);key=secrets.token_bytes(32)
    initial=random.Random(SEEDS[regime]+10).randbytes(b.SIZES[regime][1])
    v=ctx.Process(target=verifier,args=(s4,key,n,arm,vc));m=ctx.Process(target=mediator,args=(s2,s3,key,n,arm,initial,mc));a=ctx.Process(target=actor,args=(s1,n,regime,initial,ac))
    procs=(v,m,a);setup=time.perf_counter_ns()
    for proc in procs:proc.start()
    setup=time.perf_counter_ns()-setup
    for sock in (s1,s2,s3,s4):sock.close()
    for pipe in (ac,mc,vc):pipe.close()
    try:
        if not ap.poll(120) or not mp1.poll(120) or not vp.poll(120):raise TimeoutError("result")
        ar=ap.recv();mr=mp1.recv();vr=vp.recv()
    finally:
        for proc in procs:
            proc.join(5)
            if proc.is_alive():proc.terminate();proc.join()
    if any(proc.exitcode!=0 for proc in procs):raise RuntimeError("worker failed")
    if ar["decisions_sha256"]!=vr["decisions_sha256"] or ar["audit_digest_sha256"]!=mr["audit_digest_sha256"]:raise RuntimeError("audit")
    row={**ar,**mr,**vr,"setup_spawn_wall_ns":setup}
    row.update({"combined_cpu_ns":ar["actor_cpu_ns"]+mr["mediator_cpu_ns"]+vr["verifier_cpu_ns"],
        "combined_read_bytes":mr["mediator_read_bytes"]+vr["verifier_read_bytes"],"proposal_bytes":n*p.PROPOSAL.size,
        "challenge_bytes":n*b.CHALLENGE.size,"ack_bytes":2*n*b.ACK.size,"fd_transfers":2*n,
        "summed_individual_rss_highwater_kib":ar["actor_peak_rss_kib"]+mr["mediator_peak_rss_kib"]+vr["receiver_peak_rss_kib"]})
    return row
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--out",type=Path,required=True);parser.add_argument("--n",type=int,default=800);parser.add_argument("--repeats",type=int,default=8);a=parser.parse_args()
    out={"study":"R21-D24","status":"CONTROLLED_THREE_PROCESS_AUDITED_PUBLICATION_NOT_QUALIFICATION","n":a.n,"repeats":a.repeats,"seeds":SEEDS,
         "source_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),"d23_sha256":hashlib.sha256(Path(p.__file__).read_bytes()).hexdigest(),"allocations":{}}
    rnd=random.Random(202612172403)
    for regime in SEEDS:
        expected=None;blocks=[]
        for i in range(a.repeats):
            order=list(ARMS);rnd.shuffle(order);rows={}
            for arm in order:
                row=run(arm,regime,a.n)
                eq=(row["decisions_sha256"],row["audit_digest_sha256"])
                if expected is None:expected=eq
                if eq!=expected:raise RuntimeError("paired inequality")
                rows[arm]=row
            blocks.append({"order":order,"arms":rows});print(regime,i,{k:round(v["combined_cpu_ns"]/1e6,2) for k,v in rows.items()},flush=True)
        cand="exact_inline";pairs={}
        for ref in ARMS:
            if ref==cand:continue
            pairs[ref]={}
            for metric in ("combined_cpu_ns","mediator_cpu_ns","verifier_cpu_ns","wall_ns","combined_read_bytes","p99_wall_ns"):
                vals=[1-r["arms"][cand][metric]/r["arms"][ref][metric] for r in blocks]
                pairs[ref][metric]={"median":statistics.median(vals),"minimum":min(vals),"wins":sum(x>0 for x in vals),"n":len(vals)}
        out["allocations"][regime]={"blocks":blocks,"paired":pairs,"medians":{arm:{m:statistics.median(x["arms"][arm][m] for x in blocks) for m in blocks[0]["arms"][arm] if m not in ("decisions_sha256","audit_digest_sha256")} for arm in ARMS}}
    a.out.write_text(json.dumps(out,sort_keys=True,indent=2)+"\n")
    print(json.dumps({r:v["paired"] for r,v in out["allocations"].items()}))
if __name__=="__main__":main()
