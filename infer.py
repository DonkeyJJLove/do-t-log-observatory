"""Read one bounded stream from a local JSONL file or standard input."""
import argparse
import json
from pathlib import Path
import sys
from threadpoolctl import threadpool_limits

from certificate import bounded
from evaluate import load_model
from events import encode
from prepare import ROOT


def events(lines):
    for line in lines:
        if not line.strip():
            continue
        row=json.loads(line)
        if set(row)!={"time_ms","message"} or type(row["time_ms"]) is not int or not isinstance(row["message"],str):
            raise ValueError("Expected integer time_ms and string message; one ordered unit per invocation")
        if not 0 <= row["time_ms"] < 10**15:
            raise ValueError("time_ms out of supported range")
        yield row["time_ms"],encode(row["message"].encode("utf-8"))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--site",choices=("hdfs","bgl"),required=True)
    parser.add_argument("--policy",choices=("final24","committee"),default="final24")
    parser.add_argument("--input",type=Path)
    args=parser.parse_args()
    models=ROOT/"models"
    selected=json.loads((models/(args.site+"-freeze.json")).read_text())["selected"]["family"]
    model=load_model(models,args.site,selected)
    stream=args.input.open(encoding="utf-8") if args.input else sys.stdin
    try:
        with threadpool_limits(limits=1):
            if args.policy=="committee":
                result=model.stream(events(stream))
            else:
                value,count,cert=bounded(model,[events(stream)])
                result=dict(decision=int(value[0]),read=int(count[0]),early_certificate=bool(cert[0]))
        print(json.dumps(dict(site=args.site,policy=args.policy,**result)))
    finally:
        if args.input:
            stream.close()


if __name__=="__main__":
    main()
