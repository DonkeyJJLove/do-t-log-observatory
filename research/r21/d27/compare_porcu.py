"""Interleave actual pinned Go Porcupine with Python D27 on identical logs."""
from pathlib import Path
import argparse,hashlib,json,os,platform,random,statistics,subprocess,time
from r21_d27 import execute,load_histories,replay,VALID,INVALID
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--upstream',type=Path,required=True)
    p.add_argument('--root',type=Path,default=Path('../d26/external'))
    p.add_argument('--manifest',type=Path,default=Path('../d26/source-manifest.json'))
    p.add_argument('--repeats',type=int,default=20)
    p.add_argument('--cap',type=int,default=200000)
    p.add_argument('--out',type=Path,default=Path('d27-porcupine.json'))
    a=p.parse_args()
    up=a.upstream.resolve()
    histories=list(load_histories(a.root,a.manifest))
    labels={str(x['id']):x['linearizable'] for x in json.loads(a.manifest.read_text())['labels']}
    r=random.Random(3102701);blocks=[]; decisions={}
    env={**os.environ,'GOMAXPROCS':'1','GOTOOLCHAIN':'local','GOPROXY':'off','GOSUMDB':'off'}
    for j in range(a.repeats):
        order=['porcupine','hybrid','canonical'];r.shuffle(order);b={'order':order}
        for mode in order:
            if mode=='porcupine':
                out=subprocess.check_output([str(up/'d27.test'),'-test.run=^TestD27Bench$','-test.v'],cwd=up,env=env,text=True,timeout=120)
                row=json.loads(next(l[8:] for l in out.splitlines() if l.startswith('D27JSON ')))
                verdict=row.pop('decisions')
                b[mode]=row
            else:
                c=time.process_time_ns();w=time.perf_counter_ns()
                rows=[(i,execute(ops,mode,a.cap)) for i,ops in histories]
                b[mode]={'cpu_ns':time.process_time_ns()-c,'wall_ns':time.perf_counter_ns()-w}
                verdict={str(i):True if x['verdict']==VALID else False if x['verdict']==INVALID else None for i,x in rows}
                if j==0:
                    for (_,ops),(_,x) in zip(histories,rows):
                        if x['verdict']==VALID:assert replay(ops,x['trace'])
            if mode in decisions: assert decisions[mode]==verdict
            else:decisions[mode]=verdict
        blocks.append(b);print(j,{k:b[k]['cpu_ns'] for k in order},flush=True)
    scores={k:{'correct':sum(v==labels[i] for i,v in ds.items()),'wrong':sum(v is not None and v!=labels[i] for i,v in ds.items()),'abstain':sum(v is None for v in ds.values()),'median_cpu_ns':statistics.median(b[k]['cpu_ns'] for b in blocks),'median_wall_ns':statistics.median(b[k]['wall_ns'] for b in blocks)} for k,ds in decisions.items()}
    for k in ('hybrid','canonical'):
        scores[k]['paired_cpu_reduction_vs_go_median']=statistics.median(1-b[k]['cpu_ns']/b['porcupine']['cpu_ns'] for b in blocks)
        scores[k]['paired_cpu_wins_vs_go']=sum(b[k]['cpu_ns']<b['porcupine']['cpu_ns'] for b in blocks)
    report={'study':'D27-real-external-checker','status':'public_development_not_qualification','platform':platform.platform(),'python':platform.python_version(),'go':subprocess.check_output(['go','version'],env=env,text=True).strip(),'source_manifest_sha256':hashlib.sha256(a.manifest.read_bytes()).hexdigest(),'solver_sha256':hashlib.sha256(Path(__file__).with_name('r21_d27.py').read_bytes()).hexdigest(),'blocks':blocks,'decisions':decisions,'scores':scores,'cap':a.cap}
    a.out.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n');print(json.dumps(scores,indent=2))
if __name__=='__main__':main()
