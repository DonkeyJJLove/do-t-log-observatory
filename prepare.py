"""Route public archives into bounded traces; source annotations stay in a separate key."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile
import zlib

import numpy as np
from events import encode

ROOT = Path(__file__).resolve().parent
SOURCES = json.loads((ROOT / "sources.json").read_text())
HORIZON = 24
BLOCK = re.compile(rb"blk_-?\d+")
DATED = re.compile(rb"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),(\d{3})\s+\S+\s+(?:\[[^]]*\]\s+)?[^:]+:\s*(.*)")
REVISED = {"1445144423722_0024":("normal","disk full"), "1445182159119_0017":("machine down","normal"),
           "1445062781478_0020":("machine down","normal"), "1445182151478_0015":("machine down","disk full"),
           "1445182159119_0013":("disk full","machine down"), "1445182159119_0011":("disk full","machine down")}


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True, allow_nan=False)+"\n", encoding="utf-8")


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def archive(cache, name):
    spec = SOURCES[name]
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / spec["file"]
    if not target.exists():
        with tempfile.NamedTemporaryFile(dir=cache,delete=False) as f:
            stage = Path(f.name)
        try:
            subprocess.run(["curl","-fLsS","--retry","3","--output",str(stage),spec["url"]],check=True)
            if sha(stage) != spec["sha256"]:
                raise ValueError(f"{name}: downloaded checksum mismatch")
            stage.replace(target)
        finally:
            stage.unlink(missing_ok=True)
    if sha(target) != spec["sha256"]:
        raise ValueError(f"{name}: checksum mismatch")
    return zipfile.ZipFile(target)


@lru_cache(maxsize=8192)
def stamp(text, fmt):
    return int(datetime.strptime(text.decode("ascii"),fmt).replace(tzinfo=timezone.utc).timestamp())*1000


class Unit:
    def __init__(self, label, group="", revised=None):
        self.label = label
        self.group = group
        self.revised = label if revised is None else revised
        self.events = []
        self.end = -1

    def append(self, ts, message):
        self.end = max(self.end, ts)
        if len(self.events) < HORIZON:
            self.events.append((ts, encode(message)))


def hdfs(z, audit):
    units = {}
    with z.open("preprocessed/anomaly_label.csv") as f:
        next(f)
        for line in f:
            ident, label = line.strip().split(b",")
            if label not in (b"Anomaly",b"Normal"):
                raise ValueError(label)
            if zlib.crc32(ident) % 8 == 0:
                units[ident] = Unit(int(label == b"Anomaly"))
    audit["sampled_keys"] = len(units)
    with z.open("HDFS.log") as f:
        for line in f:
            audit["raw_lines"] += 1
            ids = BLOCK.findall(line)
            if not ids:
                audit["no_block_lines"] += 1
                continue
            if len(ids)>1 and any(x != ids[0] for x in ids[1:]):
                audit["multiple_block_lines"] += 1
                continue
            u = units.get(ids[0])
            if u is None:
                continue
            header, msg = line.split(b": ",1)
            t = stamp(header[:13], "%y%m%d %H%M%S")
            u.append(t, msg)
            audit["routed_lines"] += 1
    return [u for u in units.values() if u.events]


def bgl(z, audit):
    # Interleaved records are assigned by UTC date, preserving source order within a day.
    partial = defaultdict(list)
    ordinal = Counter()
    units = []
    with z.open("BGL.log") as f:
        for line in f:
            audit["raw_lines"] += 1
            fields = line.rstrip().split(None,9)
            if len(fields)<9:
                audit["unparsed_lines"] += 1
                continue
            ts = int(fields[1])
            day = ts//86400
            buf = partial[day]
            buf.append((ts, fields[0] != b"-", fields[9] if len(fields)>9 else b""))
            if len(buf)==HORIZON:
                if ordinal[day]%4==0:
                    u = Unit(int(any(row[1] for row in buf)),str(day))
                    for t,_,message in buf:
                        u.append(t*1000,message)
                    units.append(u)
                ordinal[day]+=1
                buf.clear()
    audit["incomplete_tail_lines"] = sum(map(len,partial.values()))
    audit["all_full_windows"] = sum(ordinal.values())
    return units


def hadoop(z, audit):
    labels = {}
    for line in z.read("abnormal_label.txt").decode().splitlines():
        if line.startswith("### "):
            workload = line[4:].strip()
        elif line.endswith(":"):
            condition = line[:-1].lower().strip()
        elif line.startswith("+ application_"):
            ident = line[2:].strip()
            if ident in labels:
                raise ValueError(f"Duplicate application {ident}")
            labels[ident] = (workload, condition)
    logs = defaultdict(list)
    for name in sorted(z.namelist()):
        if not name.endswith(".log"):
            continue
        app = name.split("/")[0]
        if app not in labels:
            audit["unlabelled_container_files"] += 1
            continue
        # The earliest 24 per container suffice even after chronologically merging all containers.
        import heapq
        first = []
        with z.open(name) as f:
            for lineno,line in enumerate(f):
                audit["raw_lines"] += 1
                m = DATED.match(line)
                if not m:
                    audit["unparsed_or_continuation_lines"] += 1
                    continue
                ts = stamp(m[1], "%Y-%m-%d %H:%M:%S")+int(m[2])
                row = (-ts,-lineno,m[3])
                if len(first)<HORIZON:
                    heapq.heappush(first,row)
                elif row[:2]>first[0][:2]:
                    heapq.heapreplace(first,row)
        logs[app].extend((-t,name,-line,msg) for t,line,msg in first)
    audit["declared_applications"] = len(labels)
    audit["labels_without_dated_events"] = sum(not logs.get(k) for k in labels)
    units = []
    for app,rows in sorted(logs.items()):
        if not rows:
            continue
        workload, condition = labels[app]
        revised = REVISED.get(app.removeprefix("application_"))
        if revised and revised[0]!=condition:
            raise ValueError(f"Original annotation differs: {app}")
        audit["issue56_matched"] += int(bool(revised))
        u = Unit(int(condition!="normal"),workload,int((revised[1] if revised else condition)!="normal"))
        for ts,_,_,message in sorted(rows)[:HORIZON]:
            u.append(ts,message)
        units.append(u)
    return units


def prepare(cache, out, name):
    audit = Counter()
    with archive(cache,name) as z:
        units = {"hdfs":hdfs,"bgl":bgl,"hadoop":hadoop}[name](z,audit)
    units.sort(key=lambda u:u.events[0][0])
    start = np.array([u.events[0][0] for u in units])
    end = np.array([u.end for u in units])
    roles = np.full(len(units),2,dtype=np.int8)
    if name!="hadoop":
        cohort = start//86400000 if name=="bgl" else start
        times = np.unique(cohort) if name=="bgl" else np.sort(cohort)
        b1,b2 = [times[int(len(times)*f)] for f in (.6,.8)]
        roles = np.searchsorted([b1,b2],cohort,side="right").astype(np.int8)
        if name=="hdfs":
            overlap = ((roles==0)&(end>=b1))|((roles==1)&(end>=b2))
            roles[overlap] = -1
            audit["boundary_purged"] = int(overlap.sum())
    token = np.zeros((len(units),HORIZON),dtype=np.int16)
    time = np.zeros_like(token,dtype=np.int64)
    for i, unit in enumerate(units):
        times, codes = zip(*unit.events)
        token[i,:len(times)] = codes
        time[i,:len(times)] = times
    groups = [u.group or str(u.events[0][0]//3600000) for u in units]
    out.mkdir(parents=True,exist_ok=True)
    np.savez_compressed(out/(name+".npz"), token=token,time=time)
    np.savez_compressed(out/(name+"-key.npz"), y=[u.label for u in units], revised=[u.revised for u in units],
                        role=roles,group=groups)
    save(out/(name+"-inputs.json"),dict(archive=SOURCES[name]["sha256"],audit=dict(audit),
         units=len(units),roles={k:int((roles==i).sum()) for i,k in [(-1,"purged"),(0,"train"),(1,"tune"),(2,"test")]}))
    print(name,len(units),dict(audit),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("name",choices=SOURCES)
    a=p.parse_args()
    prepare(a.cache,a.out,a.name)
