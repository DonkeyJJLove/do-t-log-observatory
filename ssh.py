"""Forecast the daemon's next explicit authentication outcome, with a separate scoring key."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import json
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

import numpy as np
from evaluate import confusion, write_csv
from prepare import sha, save

DIGEST="296610a35773f58b7c295e5407fc5ccdf48beb3c544fc14a6309addf904a2712"
URL="https://zenodo.org/records/8196385/files/SSH.tar.gz?download=1"
HEADER=re.compile(rb"^(\w{3})\s+(\d+) (\d\d):(\d\d):(\d\d) (\S+) sshd\[(\d+)\]: (.*)")
OUTCOME=re.compile(rb"^(Accepted|Failed) [^ ]+ for ")
CLOSE=re.compile(rb"disconnect|connection closed|connection reset|session closed",re.I)
TYPES=(b"invalid user", b"authentication failure", b"reverse mapping", b"input_userauth_request",
       b"connection from", b"authentication refused", b"maximum authentication attempts",
       b"pam_unix", b"identification string", b"session opened")


def fetch(cache):
    cache.mkdir(parents=True,exist_ok=True)
    target=cache/"SSH.tar.gz"
    if not target.exists():
        with tempfile.NamedTemporaryFile(dir=cache,delete=False) as tmp:
            stage=Path(tmp.name)
        try:
            subprocess.run(["curl","-fLsS","--retry","3","-o",str(stage),URL],check=True)
            if sha(stage)!=DIGEST:
                raise ValueError("Unexpected OpenSSH source bytes")
            stage.replace(target)
        finally:
            stage.unlink(missing_ok=True)
    if sha(target)!=DIGEST:
        raise ValueError("OpenSSH source checksum mismatch")
    return target


def collect(archive):
    rows=[]
    days={}
    states={}
    quality=Counter()
    with tarfile.open(archive,"r:gz") as tar:
        f=tar.extractfile("SSH.log")
        for line in f:
            quality["raw_lines"]+=1
            header=HEADER.match(line)
            if not header:
                quality["unparsed"]+=1
                continue
            month,day,h,m,s,host,pid,msg=header.groups()
            day_key=month+b" "+day
            if day_key not in days:
                days[day_key]=len(days)
                states.clear()
            date=days[day_key]
            ts=int(h)*3600+int(m)*60+int(s)
            key=(date,host,pid)
            prev,history=states.get(key,(ts,()))
            if not 0<=ts-prev<=60:
                history=()
            outcome=OUTCOME.match(msg)
            if outcome:
                rows.append((date,history,int(outcome[1]==b"Failed")))
                states.pop(key,None)
            elif CLOSE.search(msg):
                states.pop(key,None)
            else:
                lower=msg.lower()
                symbol=next((i+1 for i,tag in enumerate(TYPES) if tag in lower),0)
                states[key]=(ts,(*history,symbol)[-4:])
    quality["all_days"]=len(days)
    return rows,quality


def run(cache,out):
    out.mkdir(parents=True,exist_ok=False)
    rows,quality=collect(fetch(cache))
    t1,t2=(int(quality["all_days"]*r) for r in (.6,.8))
    train=[r for r in rows if r[0]<t1]
    tune=[r for r in rows if t1<=r[0]<t2]
    test=[r for r in rows if t2<=r[0]]
    if not train or not tune or not test:
        raise ValueError("Missing temporal partition")
    freq=Counter(r[1] for r in train)
    bad=Counter(r[1] for r in train if r[2])
    prior=sum(bad.values())/len(train)
    def prob(sig):
        return (bad[sig]+5*prior)/(freq[sig]+5)
    y_tune=[r[2] for r in tune]
    thresholds=[.1,.25,.5,.75,.9] if len(set(y_tune))==2 else [.5]
    scored=[]
    for threshold in thresholds:
        result=confusion(y_tune,[prob(r[1])>=threshold for r in tune])
        scored.append((result["ber"] or 0,result["fpr"] or 0,threshold))
    t=min(scored)[2]
    save(out/"freeze.json",dict(train=len(train),tune=len(tune),prior=prior,threshold=t,
         code=sha(Path(__file__)),archive=DIGEST,states=[dict(signature=k,n=v,failed=bad[k]) for k,v in sorted(freq.items())]))
    predicted=[int(prob(r[1])>=t) for r in test]
    predfile=out/"predictions.csv.gz"
    write_csv(predfile,["unit","decision","prefix_length"],((i,p,len(r[1])) for i,(p,r) in enumerate(zip(predicted,test))))
    seal=sha(predfile)
    y=[r[2] for r in test]
    truth=out/"key.csv.gz"
    write_csv(truth,["unit","day","failed"],((i,r[0],r[2]) for i,r in enumerate(test)))
    pattern=defaultdict(Counter)
    for _,sig,label in test:
        pattern[sig][label]+=1
    save(out/"scores.json",dict(archive=DIGEST,source=URL,audit=dict(quality),explicit_outcomes=len(rows),
         role_n=[len(train),len(tune),len(test)],role_days=[t1,t2-t1,quality["all_days"]-t2],
         failed_by_role=[sum(r[2] for r in part) for part in (train,tune,test)],
         threshold=t,score=confusion(y,predicted),baseline=confusion(y,[prior>=.5]*len(y)),
         test_nonempty=sum(bool(r[1]) for r in test),upper_correct_fixed_prefix=sum(max(c.values()) for c in pattern.values()),
         test_prefixes_with_both_labels=sum(len(c)>1 for c in pattern.values()),no_tuning_both_classes=len(set(y_tune))!=2,
         sealed=seal,key_sha=sha(truth)))
    print("OpenSSH",len(test),confusion(y,predicted))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    run(a.cache,a.out)
