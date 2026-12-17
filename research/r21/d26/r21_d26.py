"""Sound, incomplete single-register contradiction certificates. Python stdlib only."""
from dataclasses import dataclass
from bisect import bisect_left
from collections import defaultdict
from pathlib import Path
import argparse, hashlib, json, platform, random, re, statistics, time

@dataclass(frozen=True)
class Op:
    i: int
    start: int
    end: int
    kind: str
    args: tuple
    status: str
    output: object = None

    def anchor(self):
        if self.status == 'ok':
            return (True, self.output if self.kind == 'read' else self.args[-1])
        return (False, None)

    def producer(self):
        return self.kind in ('write', 'cas') and self.status in ('ok', 'unknown')

PAT = re.compile(r'^INFO  jepsen\.util - (\d+)\s+:(invoke|ok|fail|info)\s+:(read|write|cas)\s+(.+?)\s*$')
def value(s):
    return None if s == 'nil' else int(s)
def args(kind,s):
    if kind == 'read':
        if s != 'nil': raise ValueError('read invocation not nil')
        return ()
    if kind == 'write': return (int(s),)
    m = re.fullmatch(r'\[(\d+)\s+(\d+)\]',s)
    if not m: raise ValueError('bad CAS')
    return tuple(map(int,m.groups()))

def parse(raw):
    pending, ops = {}, []
    lines = raw.decode('utf-8').splitlines()
    info = 0
    for pos,line in enumerate(lines):
        m = PAT.match(line)
        if not m:
            if line.startswith('INFO  jepsen.util -') and re.search(r':(invoke|ok|fail|info)\s+:(read|write|cas)',line):
                raise ValueError('unrecognized relevant line')
            continue
        pid,status,kind,s = m.groups()
        if status == 'invoke':
            if pid in pending: raise ValueError('overlapping invocations on same process')
            pending[pid] = (pos,kind,args(kind,s))
            continue
        if pid not in pending: raise ValueError('response without invocation')
        start,k,a = pending[pid]
        if k != kind: raise ValueError('kind mismatch')
        if status == 'info':
            if kind not in ('write','cas') or s != ':timed-out':
                raise ValueError('unexpected info')
            info += 1
            continue
        del pending[pid]
        if kind == 'read':
            if status == 'ok': out = value(s)
            elif s == ':timed-out': status,out = 'unknown',None
            else: raise ValueError('unexpected read failure')
        else:
            if args(kind,s) != a or (kind=='write' and status!='ok'):
                raise ValueError('unexpected completion payload')
            out = None
        ops.append(Op(start,start,pos,kind,a,status,out))
    for j,(start,k,a) in enumerate(pending.values()):
        ops.append(Op(start,start,len(lines)+j,k,a,'unknown'))
    return sorted(ops,key=lambda o:o.start), {'lines':len(lines),'pending':len(pending),'info':info}

class ProducerIndex:
    def __init__(self,ops):
        self.by = defaultdict(list)
        for o in ops:
            if o.producer(): self.by[o.args[-1]].append((o.start,o.end,o.i))
        self.prefix={}
        for v,rows in self.by.items():
            rows.sort()
            starts=[]; tops=[]; best=[]
            for start,end,i in rows:
                best=sorted(best+[(end,i)],reverse=True)[:2]
                starts.append(start); tops.append(tuple(best))
            self.prefix[v]=(starts,tops)
    def end(self,v,b):
        if v not in self.prefix: return -2
        ss,ts=self.prefix[v]
        p=bisect_left(ss,b.end)-1
        if p<0:return -2
        return next((e for e,i in ts[p] if i!=b.i),-2)

def scan(ops,mode='two',first=True):
    """Same certificate for 'all', 'distinct', 'two'; 'writes' is an ablation."""
    ix=ProducerIndex(ops)
    values={None}|set(ix.by)
    # Include observed/required values to handle impossible values not in producer domain.
    for o in ops:
        if o.kind=='read' and o.status=='ok': values.add(o.output)
        if o.kind=='cas': values.add(o.args[0])
    anchors=[]
    for o in ops:
        known,v=o.anchor()
        if known and (mode!='writes' or o.kind=='write'):
            anchors.append((o.end,o.start,o.i,v))
    anchors.sort()
    seen=[(-1,-1,-1,None)]
    latest={None:(-1,-1,None)}
    top=[(-1,-1,None)]
    j=0; checks=0; probes=0; witnesses=[]; query_count=0
    def add(a):
        if mode=='all': seen.append(a)
        elif mode=='distinct':
            s,i,v=a[1:]
            if v not in latest or s>latest[v][0]:latest[v]=(s,i,v)
        else:
            s,i,v=a[1:]
            candidate=a[1:]
            s,i,v=candidate
            if mode=='writes':
                if s>top[0][0]:top[0]=candidate
            elif v==top[0][2]:
                if s>top[0][0]:top[0]=candidate
            elif s>top[0][0]:
                if len(top)==1:top.append(top[0])
                else:top[1]=top[0]
                top[0]=candidate
            elif len(top)==1:
                top.append(candidate)
            elif s>top[1][0]:
                top[1]=candidate
    for b in sorted(ops,key=lambda o:o.start):
        while j<len(anchors) and anchors[j][0]<b.start:
            add(anchors[j]);j+=1
        if b.status=='unknown' or b.kind=='write':continue
        if b.kind=='read' and b.status=='ok': required={b.output}
        elif b.kind=='cas' and b.status=='ok': required={b.args[0]}
        elif b.kind=='cas' and b.status=='fail': required=values-{b.args[0]}
        else:continue
        query_count+=1
        rejected=[]; feasible=False
        for v in sorted(required,key=lambda x:(x is not None,0 if x is None else x)):
            probes+=1; max_end=ix.end(v,b)
            blocker=None
            if mode=='two':
                a=top[0] if top[0][2]!=v else (top[1] if len(top)==2 else None)
                if a is not None:
                    checks+=1
                    s,i,av=a
                    if max_end<=s:
                        blocker={'anchor_id':i,'anchor_start':s,'anchor_value':av,'required_value':v,'latest_producer_end':max_end}
            else:
                if mode=='all': options=[(s,i,av) for _,s,i,av in seen]
                elif mode=='distinct':options=latest.values()
                else:options=[(-1,-1,None),*top]
                for s,i,av in options:
                    checks+=1
                    if av!=v and max_end<=s:
                        blocker={'anchor_id':i,'anchor_start':s,'anchor_value':av,'required_value':v,'latest_producer_end':max_end}
                        break
            if blocker is None:
                feasible=True
                break
            rejected.append(blocker)
        if not feasible:
            witnesses.append({'op_id':b.i,'kind':b.kind,'status':b.status,'rejected':rejected})
            if first:break
    return {'contradiction':bool(witnesses),'witnesses':witnesses,'anchor_checks':checks,'value_probes':probes,'queries':query_count}

def evaluate(root,manifest,repeats):
    m=json.loads(manifest.read_text())
    rows=[]; histories=[]
    for meta in m['labels']:
        raw=(root/meta['name']).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=meta['sha256'] or hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()!=meta['blob']:
            raise ValueError('source mismatch '+meta['name'])
        try:
            ops,counts=parse(raw)
        except ValueError as ex:
            rows.append({'id':meta['id'],'parser_abstain':str(ex)});continue
        histories.append((meta['id'],ops))
        # exhaustive check before reading label during scoring
        result={mode:scan(ops,mode,False) for mode in ('writes','all','distinct','two')}
        sets={k:{w['op_id'] for w in v['witnesses']} for k,v in result.items()}
        if not sets['all']==sets['distinct']==sets['two']:raise AssertionError(meta['id'])
        rows.append({'id':meta['id'],'operations':len(ops),'counts':counts,'results':result})
    labels={r['id']:r['linearizable'] for r in m['labels']}
    summary={}
    for mode in ('writes','all','distinct','two'):
        failures=[row['id'] for row in rows if row.get('results',{}).get(mode,{}).get('contradiction')]
        summary[mode]={'witnessed_invalid':sum(not labels[i] for i in failures),'witnessed_valid':sum(labels[i] for i in failures),'abstentions':len(rows)-len(failures),'checks':sum(row.get('results',{}).get(mode,{}).get('anchor_checks',0) for row in rows),'value_probes':sum(row.get('results',{}).get(mode,{}).get('value_probes',0) for row in rows),'witness_count':sum(len(row.get('results',{}).get(mode,{}).get('witnesses',[])) for row in rows)}
    blocks=[]
    rng=random.Random(31026)
    for _ in range(repeats):
        order=['all','distinct','two','writes'];rng.shuffle(order); block={}
        for mode in order:
            c=time.process_time_ns();w=time.perf_counter_ns()
            checksum=sum(scan(ops,mode,False)['contradiction'] for _,ops in histories)
            block[mode]={'cpu_ns':time.process_time_ns()-c,'wall_ns':time.perf_counter_ns()-w,'checksum':checksum}
        blocks.append(block)
    medians={k:{metric:statistics.median(b[k][metric] for b in blocks) for metric in ('cpu_ns','wall_ns')} for k in summary}
    return {'study':'D26','source_commit':m['commit'],'source_manifest_sha256':hashlib.sha256(manifest.read_bytes()).hexdigest(),'source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'environment':platform.platform(),'python':platform.python_version(),'valid_labels':sum(labels.values()),'invalid_labels':len(labels)-sum(labels.values()),'parsed':len(histories),'operations':sum(len(o) for _,o in histories),'rows':rows,'summary':summary,'blocks':blocks,'medians':medians,'status':'development_external_public_labels_NOT_blind_NOT_qualification'}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,default=Path('external'));p.add_argument('--manifest',type=Path,default=Path('source-manifest.json'));p.add_argument('--out',type=Path,default=Path('d26-full.json'));p.add_argument('--repeats',type=int,default=25)
    a=p.parse_args(); r=evaluate(a.root,a.manifest,a.repeats);a.out.write_text(json.dumps(r,sort_keys=True,indent=2)+'\n');print(json.dumps({k:v for k,v in r.items() if k not in ('rows','blocks')},indent=2))
