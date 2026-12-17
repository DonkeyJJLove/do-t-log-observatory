"""Audit source-equivalence and evidence scope; never qualify a dev chain."""
import argparse,gzip,hashlib,json
from pathlib import Path
def load(path):
    raw=path.read_bytes()
    if path.suffix==".gz":raw=gzip.decompress(raw)
    return json.loads(raw),hashlib.sha256(raw).hexdigest()
def analyze(files):
    records={};d={}
    for path in files:
        r,sha=load(path);records[r["study"]]=sha;d[r["study"]]=r
    if set(d)!={f"R21-D{i}" for i in range(19,25)}:raise ValueError("required studies")
    result={"status":"BLOCKED_NO_FINAL_R21_DATA","sources":records,"development_findings":{}}
    d19=d["R21-D19"];result["development_findings"]["D19"]={"all_arms_identical_quality":all(r["score"]["correct_fraction"]==1 for r in d19["allocations"].values()),"new_information_placement_not_matched_full_budget":True}
    d20=d["R21-D20"];result["development_findings"]["D20"]=[{"allocation":role,"readback_cap_bytes":int(cap),"gain_pp_vs_readback_collector":x["paired"]["readback_collector"]["gain_pp"],"gain_pp_vs_equally_informed_grouped":x["paired"]["inline_grouped_reference"]["gain_pp"],"sensitivity_including_abstention":x["scores"]["inline_coalesced_collector"]["sensitivity_including_abstention"]} for role,rows in d20["allocations"].items() for cap,x in rows.items()]
    d21=d["R21-D21"];result["development_findings"]["D21"]={"chain_generations":d21["n"],"correct":d21["correct"],"blocked_mutations":d21["totals"]["blocked"],"one_dependent_chain":True}
    d23=d["R21-D23"];result["development_findings"]["D23"]={"chain_generations":d23["n"],"signed":d23["mediator"]["signed"],"rejected":d23["mediator"]["rejected"],"checked":d23["verifier"]["checked"],"same_user_controlled_processes":True}
    for stage in (22,24):
        study=d[f"R21-D{stage}"];z=[]
        ref="binary_two" if stage==22 else "digest_inline"
        for role,r in study["allocations"].items():
            for block in r["blocks"]:
                rows=block["arms"]
                if len({v["decisions_sha256"] for v in rows.values()})!=1:raise ValueError("quality mismatch")
                if any(v["correct"]!=study["n"] for v in rows.values()):raise ValueError("incorrect")
            z.append({"allocation":role,"equal_quality_gain_pp":0,"equally_informed_reference":ref,"reference_cpu_saving_paired_median":r["paired"][ref]["combined_cpu_ns"]["median"]})
        result["development_findings"][f"D{stage}"]=z
    result["full_qualification_passes"]=0
    result["blockers"]=["controlled development only; no preregistered independent final labels/custody","equal-information reference ties quality; D20 gains are against readback with different information availability","partial resource measurements, not matched full resource caps","D21-D24 chains and repetitions are dependent"]
    return result
def main():
    p=argparse.ArgumentParser();p.add_argument("files",type=Path,nargs="+");p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    a.out.write_text(json.dumps(analyze(a.files),sort_keys=True,indent=2)+"\n")
if __name__=="__main__":main()
