"""Rebuild all experiments from the original archives and compare with the release."""
import argparse
import os
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parent


def run(*args):
    env=dict(os.environ,OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",MKL_NUM_THREADS="1")
    subprocess.run([sys.executable,*map(str,args)],cwd=ROOT,env=env,check=True)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--cache",type=Path,default=Path("data"))
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--refit",action="store_true",help="Rebuild and compare the archived model hashes")
    a=p.parse_args()
    cache=a.cache.resolve()
    out=a.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    prepared=out/"prepared"
    for site in ("hdfs","bgl","hadoop"):
        run("prepare.py","--cache",cache,"--out",prepared,site)
    models=ROOT/"models"
    if a.refit:
        models=out/"models"
        run("train.py","--data",prepared,"--out",models)
        for name,expected in json.loads((ROOT/"model-freeze.json").read_text()).items():
            if hashlib.sha256((models/name).read_bytes()).hexdigest() != expected:
                raise ValueError(f"Refitted artifact differs from the frozen version: {name}")
    results=out/"evidence"
    run("evaluate.py","--data",prepared,"--models",models,"--out",results)
    run("certificate.py","--data",prepared,"--models",models,"--out",results/"certificate")
    run("ssh.py","--cache",cache,"--out",results/"ssh")
    run("history/replay.py","--cache",cache,"--out",results/"history.json")
    run("verify.py","--replay",results)


if __name__=="__main__":
    main()
