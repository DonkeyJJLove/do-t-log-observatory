"""Independent audit of public ledgers; no scientific libraries required."""
import argparse
from collections import Counter
import csv
import gzip
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parent
def sha(f):
    with f.open("rb") as s:
        return hashlib.file_digest(s,"sha256").hexdigest()
def load(path):
    return json.loads(path.read_text())
def require(ok,where):
    if not ok:
        raise ValueError(str(where))
def read(path):
    with gzip.open(path,"rt",newline="") as s:
        rows=list(csv.DictReader(s))
    by_id={int(row["unit"]):row for row in rows}
    require(len(by_id)==len(rows),path)
    return by_id
def matrix(p,k,col="decision",label="label"):
    counts=Counter((int(k[i][label]),int(r[col])) for i,r in p.items())
    return dict(tn=counts[0,0],fp=counts[0,1],fn=counts[1,0],tp=counts[1,1])
def check_cm(stored,actual):
    require(all(stored[k]==v for k,v in actual.items()),actual)
def audit(root):
    for site in ("hdfs","bgl","hadoop"):
        res=load(root/(site+"-scores.json"))
        pp=root/(site+"-predictions.csv.gz")
        kk=root/(site+"-key.csv.gz")
        p,k=read(pp),read(kk)
        require(sha(pp)==res["seal"] and sha(kk)==res["key"] and p.keys()==k.keys(),site)
        for column in ("decision","full","v4","v8","v24","alternative","drop_fifth"):
            check_cm(res["scores"][column],matrix(p,k,column))
        check_cm(res["revised_labels"],matrix(p,k,label="label_issue56"))
        require(all(r["full"]==r["decision"] and int(r["full"])==int(sum(int(r[c]) for c in ("v4","v8","v24"))>=2) for r in p.values()),site)
        saved=sum(int(r["available"])-int(r["read"]) for r in p.values())
        require(saved==res["reads_saved"],site)
        certfile=root/"certificate"/(site+".csv.gz")
        cert=read(certfile)
        record=load(root/"certificate"/(site+".json"))
        require(cert.keys()==k.keys() and record["sealed"]==sha(certfile),site)
        require(all(r["decision"]==r["full24"]==p[i]["v24"] and 0<int(r["read"])<=int(r["available"]) for i,r in cert.items()),site)
        require(sum(int(r["available"])-int(r["read"]) for r in cert.values())==record["saved"],site)
        check_cm(record["score"],matrix(cert,k))
    history=load(root/"history.json")
    expected=load(ROOT/"history/expected.json")
    for site,entry in history.items():
        require(entry["result"]==expected[site] and entry["development_counts_match"],site)
        require(entry["exact_split"]==(site=="openstack"),site)
    require(history["hdfs"]["split_differences"][0]["role"]==0 and len(history["hdfs"]["unassigned"])==1,"history/hdfs")
    here=root/"ssh"
    record=load(here/"scores.json")
    p,k=read(here/"predictions.csv.gz"),read(here/"key.csv.gz")
    require(p.keys()==k.keys() and sha(here/"predictions.csv.gz")==record["sealed"] and sha(here/"key.csv.gz")==record["key_sha"],"ssh")
    check_cm(record["score"],matrix(p,k,label="failed"))
    require(sum(int(r["prefix_length"])>0 for r in p.values())==record["test_nonempty"],"ssh")
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--replay",type=Path)
    args=parser.parse_args()
    for name,value in load(ROOT/"MANIFEST.json").items():
        require(sha(ROOT/name)==value,name)
    ref=ROOT/"evidence"
    audit(ref)
    if args.replay:
        audit(args.replay)
        for p in ref.rglob("*"):
            if p.is_file() and not p.name.endswith("-timing.json"):
                require(sha(p)==sha(args.replay/p.relative_to(ref)),p.relative_to(ref))
    print("OK: checksums, confusion matrices, read counts and decision equivalence.")
if __name__=="__main__":
    main()
