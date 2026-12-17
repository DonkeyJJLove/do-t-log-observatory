"""D27: exact search with sound canonicalization of observation-only operations."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import argparse, hashlib, json, platform, random, statistics, time
from r21_d26 import Op, parse, scan

ABSTAIN = 'unknown'
INVALID = 'invalid'
VALID = 'valid'

def key(o):
    # Identical sequential transition functions; not necessarily maximal grouping.
    return (o.kind, o.status, o.args, o.output)

def is_observation(o):
    # Always nonmutating for every allowed input state. Do NOT include a
    # write of the current value or a temporarily ineffective unknown CAS.
    return (
        o.kind == 'read' or
        (o.kind == 'cas' and (o.status == 'fail' or o.args[0]==o.args[1]))
    )

def step(o,s):
    if o.kind=='write':
        return True,o.args[0]
    if o.kind=='read':
        return o.status=='unknown' or o.output==s,s
    a,b=o.args
    if o.status=='unknown':
        return True,b if s==a else s
    if o.status=='ok':
        return s==a,b
    return s!=a,s

@dataclass
class Limit(Exception):
    pass

def solve(ops,mode='canonical',cap=200_000):
    # Sort by completion, so identical ready operations choose earliest
    # deadline representative. The mask encodes all already-executed ops.
    items=sorted(ops,key=lambda o:(o.end,o.start,o.i))
    n=len(items); full=(1<<n)-1
    # Interval-order specialization: ready iff start <= earliest pending end.
    by_start=sorted(range(n),key=lambda j:items[j].start)
    active_mask=0;j=0;eligible=[]
    for a in items:
        while j<n and items[by_start[j]].start<=a.end:
            active_mask |= 1<<by_start[j];j+=1
        eligible.append(active_mask)
    obs=[is_observation(o) for o in items]
    keys=[key(o) for o in items]
    # All operations whose start precedes earliest outstanding completion
    # can be ready; prefices of end-sorted list are already completed.
    # Cache is exact even across different schedules with same (mask,value).
    rejected=set(); visits=calls=transitions=memo_hits=forced=symmetry=0
    trace=[]
    def visit(mask,state):
        nonlocal visits,calls,transitions,memo_hits,forced,symmetry
        calls+=1
        if mask==full:return True
        k=(mask,state)
        if k in rejected:
            memo_hits+=1;return False
        visits+=1
        if visits>cap:raise Limit()
        todo=full^mask
        # Exact set of available operations without scanning all pending ops.
        earliest=(todo&-todo).bit_length()-1
        todo &= eligible[earliest]
        ready=[]
        while todo:
            bit=todo&-todo;todo^=bit;i=bit.bit_length()-1
            transitions+=1
            ok,next_state=step(items[i],state)
            if ok:
                ready.append((i,bit,next_state))
                if mode!='plain' and obs[i]:
                    forced+=1
                    # Legal state-preserving action can commute left
                    # across the prior steps of any valid continuation.
                    trace.append(items[i].i)
                    if visit(mask|bit,state):return True
                    trace.pop();rejected.add(k);return False
        seen=set()
        for i,bit,next_state in ready:
            if mode=='canonical':
                z=keys[i]
                if z in seen:
                    symmetry+=1
                    continue
                seen.add(z)
            trace.append(items[i].i)
            if visit(mask|bit,next_state):return True
            trace.pop()
        rejected.add(k)
        return False
    try:
        verdict=VALID if visit(0,None) else INVALID
    except Limit:
        verdict=ABSTAIN; trace=[]
    return {'verdict':verdict,'visits':visits,'calls':calls,'transition_checks':transitions,'memo_hits':memo_hits,'forced':forced,'symmetry_skipped':symmetry,'rejected_states':len(rejected),'trace':trace if verdict==VALID else []}

def hybrid(ops,cap):
    w=scan(ops,'two',True)
    if w['contradiction']:
        return {'verdict':INVALID,'method':'d26','witness':w['witnesses'][0],'visits':0,'calls':0,'transition_checks':0}
    r=solve(ops,'canonical',cap);r['method']='canonical';return r

def replay(ops,trace):
    # Independent verifier of a positive linearization, checking every
    # original real-time predecessor directly, not the solver's masks.
    by={o.i:o for o in ops};done=set();state=None
    if len(trace)!=len(ops) or len(set(trace))!=len(ops):return False
    for i in trace:
        if i not in by:return False
        b=by[i]
        if any(a.end<b.start and a.i not in done for a in ops):return False
        # deliberately different implementation of the transition model
        if b.kind=='write':state=b.args[0]
        elif b.kind=='read':
            if b.status=='ok' and b.output!=state:return False
        elif b.status=='unknown':
            if state==b.args[0]:state=b.args[1]
        elif b.status=='ok':
            if state!=b.args[0]:return False
            state=b.args[1]
        elif state==b.args[0]:return False
        done.add(i)
    return True

def execute(ops,mode,cap):
    if mode=='d26':
        r=scan(ops,'two',True)
        return {'verdict':INVALID if r['contradiction'] else ABSTAIN,'witnesses':r['witnesses'],'visits':0,'transition_checks':0}
    if mode=='hybrid':return hybrid(ops,cap)
    return solve(ops,mode,cap)

def load_histories(root,manifest):
    m=json.loads(manifest.read_text())
    for item in m['labels']:
        raw=(root/item['name']).read_bytes()
        assert hashlib.sha256(raw).hexdigest()==item['sha256']
        assert hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()==item['blob']
        ops,_=parse(raw)
        yield item['id'],ops

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,default=Path('../d26/external'))
    p.add_argument('--manifest',type=Path,default=Path('../d26/source-manifest.json'))
    p.add_argument('--cap',type=int,default=200000);p.add_argument('--repeats',type=int,default=5)
    p.add_argument('--out',type=Path,default=Path('d27-full.json'))
    p.add_argument('--modes',nargs='+',default=['d26','plain','greedy','canonical','hybrid'])
    a=p.parse_args()
    histories=list(load_histories(a.root,a.manifest))
    results={}; blocks=[]; rng=random.Random(31027)
    for k in range(a.repeats):
        order=a.modes[:];rng.shuffle(order);block={}
        for mode in order:
            c=time.process_time_ns();w=time.perf_counter_ns()
            data=[(i,execute(ops,mode,a.cap)) for i,ops in histories]
            block[mode]={'cpu_ns':time.process_time_ns()-c,'wall_ns':time.perf_counter_ns()-w}
            if mode in results:assert results[mode]==dict(data)
            else:
                results[mode]=dict(data)
                for ((i,ops),(j,r)) in zip(histories,data):
                    assert i==j
                    if r['verdict']==VALID:assert replay(ops,r['trace'])
            print(k,mode,block[mode],{v:sum(r['verdict']==v for _,r in data) for v in (VALID,INVALID,ABSTAIN)},flush=True)
        blocks.append(block)
    labels={r['id']:VALID if r['linearizable'] else INVALID for r in json.loads(a.manifest.read_text())['labels']}
    summary={}
    for mode,data in results.items():
        summary[mode]={'correct':sum(r['verdict']==labels[i] for i,r in data.items()),'wrong':sum(r['verdict'] not in (labels[i],ABSTAIN) for i,r in data.items()),'abstain':sum(r['verdict']==ABSTAIN for r in data.values()),'invalid_detected':sum(r['verdict']==INVALID and labels[i]==INVALID for i,r in data.items()),'valid_detected':sum(r['verdict']==VALID and labels[i]==VALID for i,r in data.items()),'visits':sum(r['visits'] for r in data.values()),'transition_checks':sum(r['transition_checks'] for r in data.values()),'median_cpu_ns':statistics.median(b[mode]['cpu_ns'] for b in blocks),'median_wall_ns':statistics.median(b[mode]['wall_ns'] for b in blocks)}
    report={'study':'D27','status':'development_open_labels_not_qualification','source_manifest_sha256':hashlib.sha256(a.manifest.read_bytes()).hexdigest(),'source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'environment':platform.platform(),'python':platform.python_version(),'cap_per_history':a.cap,'histories':len(histories),'operations':sum(len(ops) for _,ops in histories),'labels':labels,'results':results,'summary':summary,'blocks':blocks}
    a.out.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n');print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
