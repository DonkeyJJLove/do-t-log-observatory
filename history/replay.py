"""Recompute the original finite-horizon Cycle 1 results from ordered public data."""
import argparse
from collections import Counter
import hashlib
from itertools import islice
import json
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parent
REV = "5296693689e855576689ee0b98ea497bf7d8f513"
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def load(name):
    return json.loads((ROOT / name).read_text())


def verified_source(cache, directory, name, digest):
    source = cache / "ait-source" / directory / name
    source.parent.mkdir(parents=True, exist_ok=True)
    def verified(path):
        size = path.stat().st_size
        git = hashlib.sha1(f"blob {size}\0".encode())
        sha = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                git.update(chunk)
                sha.update(chunk)
        if git.hexdigest() != digest:
            raise ValueError(f"Unexpected Git blob for {name}")
        return sha.hexdigest()
    if not source.exists():
        url = f"https://raw.githubusercontent.com/ait-aecid/anomaly-detection-log-datasets/{REV}/{directory}/{name}"
        with NamedTemporaryFile(dir=source.parent, delete=False) as f:
            stage = Path(f.name)
        try:
            subprocess.run(["curl", "-fLsS", "--retry", "3", "-o", str(stage), url], check=True)
            verified(stage)
            stage.replace(source)
        finally:
            stage.unlink(missing_ok=True)
    return source, verified(source)


def signature(sequence, vocabulary):
    counts = Counter(sequence)
    digits = [min(3, counts[v]) for v in vocabulary]
    digits.extend([0] * (-len(digits) % 3))
    return "".join(ALPHABET[a * 16 + b * 4 + c] for a, b, c in zip(*[iter(digits)] * 3))


class Reader:
    def __init__(self, model):
        self.model = model
        self.index = {value: i for i, value in enumerate(model["vocab"])}
        weights = model["weights"]
        self.negative = sorted((i for i,w in enumerate(weights) if w < 0), key=weights.__getitem__)
        self.positive = sorted((i for i,w in enumerate(weights) if w > 0), key=weights.__getitem__, reverse=True)

    def evaluate(self, sequence, shorten):
        m = self.model
        weights, cap = m["weights"], m["cap"]
        counts = [0] * len(weights)
        score, used = m["bias"], 0
        def extreme(order):
            remaining, bound = m["H"] - used, score
            for i in order:
                extra = min(cap - counts[i], remaining)
                bound += extra * weights[i]
                remaining -= extra
                if remaining == 0:
                    break
            return bound
        for event in islice(iter(sequence), m["H"]):
            used += 1
            index = self.index.get(event, len(weights) - 1)
            if counts[index] < cap:
                counts[index] += 1
                score += weights[index]
            if shorten:
                if extreme(self.negative) >= m["threshold"]:
                    return 1, used
                if extreme(self.positive) < m["threshold"]:
                    return 0, used
        return int(score >= m["threshold"]), used


def replay(site, cfg, cache):
    split = load(site + "_pattern_disjoint_split.json")
    model = Reader(load(site + "_finite.json"))
    assignment = {}
    for j,key in enumerate(split["keys"]):
        roles = [role for role in range(3) if sum(split["counts"][role][j])]
        if len(roles) != 1:
            raise ValueError("Invalid split")
        assignment[key] = roles[0]
    observed, hits, exposure, disagreement = Counter(), Counter(), Counter(), Counter()
    seen = raw_events = total = horizon = reads = 0
    sources = {}
    unassigned = []
    for spec in cfg["sources"]:
        name = f"{site}_{spec['name']}"
        path, sources[name] = verified_source(cache,cfg["directory"],name,spec["git_blob_sha1"])
        label = int(spec["name"] == "test_abnormal")
        with path.open() as stream:
            rows = islice(stream,spec["lines"][1]) if "lines" in spec else stream
            n = 0
            for line in rows:
                payload = line.split(",",1)[1] if site == "openstack" else line
                seq = tuple(map(int,payload.split()))
                n += 1
                raw_events += len(seq)
                key = signature(seq,cfg["vocab"])
                if key not in assignment:
                    unassigned.append(dict(source=name,line=n,signature=key,label=label,events=len(seq)))
                    continue
                role = assignment[key]
                observed[role,key,label] += 1
                if role != 2:
                    continue
                full, available = model.evaluate(seq,False)
                early, acquired = model.evaluate(seq,True)
                hits[label,early] += 1
                exposure[label] += int(acquired < available)
                disagreement[label] += int(full != early)
                total += len(seq)
                horizon += available
                reads += acquired
            if n != spec["n"]:
                raise ValueError(name)
            seen += n
    split_differences = []
    for j,key in enumerate(split["keys"]):
        for role in range(3):
            actual = [observed[role,key,y] for y in range(2)]
            expected = split["counts"][role][j]
            if actual != expected:
                split_differences.append(dict(signature=key,role=role,actual=actual,archived=expected))
    if (seen, raw_events) != (cfg["n"], cfg["raw_event_count"]):
        raise ValueError(site)
    result = dict(n=sum(hits.values()), tn=hits[0,0], fp=hits[0,1], fn=hits[1,0], tp=hits[1,1],
                  earlyTruth=[exposure[0],exposure[1]], disagreement=[disagreement[0],disagreement[1]],
                  certifiedSaved=horizon-reads,horizonEvents=horizon,totalEvents=total,truncation=total-horizon)
    archived = load("expected.json")[site]
    exact_split = not unassigned and not split_differences
    if site == "openstack" and (not exact_split or result != archived):
        raise ValueError("OpenStack historical replay changed")
    if len(unassigned)>1 or len(split_differences)>1:
        raise ValueError("Unexpected additional historical split discrepancies")
    return dict(result=result,source_sha256=sources,input_sequences=seen,input_events=raw_events,
                exact_split=exact_split,unassigned=unassigned,split_differences=split_differences,
                development_counts_match=(result==archived), archived_counts=archived,
                distinct_patterns=len(assignment), horizon=model.model["H"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    args = parser.parse_args()
    cfg = load("sources.json")
    results = {site:replay(site,cfg[site],args.cache) for site in ("hdfs","openstack")}
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(results,indent=2,sort_keys=True)+"\n")
    print("Cycle 1: evaluated archived models; see exact_split, unassigned and development_counts_match.")
