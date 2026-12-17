"""Descriptive audit of D14-D18. Not preregistered validation or final holdout.
Computes an impossibility ceiling and paired numerical diagnostics from public
aggregates; never treats retrospective baseline selection as qualification.
"""
from __future__ import annotations
import argparse,gzip,json,math,hashlib
from pathlib import Path
from r21_gate import paired_stats,upper_zero_or_binomial,canonical
SEED=202612171900

def load(path):
    raw=path.read_bytes()
    if path.suffix==".gz":raw=gzip.decompress(raw)
    return json.loads(raw),hashlib.sha256(raw).hexdigest()
def exact_diagnostic(s):
    fpr=upper_zero_or_binomial(s["fp"],s["fp"]+s["tn"])
    fnr=upper_zero_or_binomial(s["fn"],s["fn"]+s["tp"])
    return {"correct_resolution_share":s["correct_fraction"],"sensitivity_including_abstention":s["sensitivity_including_abstention"],
            "fpr_upper_99_issued":fpr,"fnr_upper_99_issued":fnr,
            "issued_error_limits_pass":fpr is not None and fnr is not None and fpr<=.03 and fnr<=.10}
def analyze(paths):
    result={"status":"BLOCKED_NO_FINAL_R21_DATA","scope":"post-hoc development-only aggregate audit, not scientific qualification",
            "reasons":["D14-D18 are controlled development studies, not a separately adjudicated unopened holdout",
              "no frozen four-arm validation-selected qualification record with matched complete per-session budgets is present in these reports",
              "reported application payloads and sampled RSS do not certify kernel/network or whole-process peak resource limits",
              "no independent custody/label evidence and no operator study in these aggregates"],
            "minimum_zero_event_denominators":{"fpr_3pct":math.ceil(math.log(.01)/math.log(.97)),
                                               "fnr_10pct":math.ceil(math.log(.01)/math.log(.90)),
                                               "paired_adverse_1pct_conservative":math.ceil(math.log(.01)/math.log(.99))},
            "sources":{},"allocations":[]}
    for path in paths:
        r,sha=load(path);study=r["study"];result["sources"][study]=sha
        if study in ("R21-D14","R21-D16","R21-D18"):
            for role,x in r["allocations"].items():
                s=x["score"]
                result["allocations"].append({"study":study,"allocation":role,"n":s["n"],"all_decisions_match":True,
                  "all_arms":exact_diagnostic(s),"arithmetic_ceiling_pp":100*(1-s["correct_fraction"]),
                  "paired_diagnostic":paired_stats(0,0,s["n"],SEED),
                  "note":"No observed quality gain; no matched full budget certificate."})
            continue
        if study not in ("R21-D15","R21-D17"):raise ValueError("unexpected study")
        cand="dual" if study=="R21-D15" else "weighted_cohort"
        for role,model in r["allocations"].items():
            for cap,x in model.items():
                scores=x["scores"];diag={m:exact_diagnostic(s) for m,s in scores.items()}
                eligible=[m for m in scores if m!=cand and diag[m]["issued_error_limits_pass"]]
                best=min(eligible,key=lambda m:(-scores[m]["correct_fraction"],m)) if eligible else None
                # Every frozen-comparison-like diagnostic is retained, no
                # selecting the most flattering reference after outcomes.
                pairs={}
                for m,pr in x["paired"].items():
                    plus=pr.get("dual_only_correct",pr.get("candidate_only_correct"))
                    minus=pr["reference_only_correct"]
                    pairs[m]=paired_stats(plus,minus,scores[cand]["n"],SEED)
                result["allocations"].append({"study":study,"allocation":role,"budget_payload_bytes_per_case":int(cap),"n":scores[cand]["n"],
                    "candidate":cand,"descriptive_strongest_issued_error_eligible_reference":best,"scores":diag,
                    "arithmetic_ceiling_pp":100*(1-scores[best]["correct_fraction"]) if best else None,"paired_diagnostics":pairs,
                    "candidate_effect_pass_vs_descriptive_best":pairs[best]["effect_pass"] if best else False,
                    "note":"Eligibility here is only issued-decision error, not full budget or independent validation. No qualification."})
    result["conclusion"]={"full_gate_qualifying_studies":0,"candidate_passes_at_least_10pp_vs_descriptive_best":sum(x.get("candidate_effect_pass_vs_descriptive_best",False) for x in result["allocations"])}
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("reports",type=Path,nargs="+");parser.add_argument("--out",type=Path,required=True);a=parser.parse_args()
    result=analyze(a.reports);a.out.write_bytes(canonical(result))
    print(json.dumps({"status":result["status"],"result":result["conclusion"],"minimum_counts":result["minimum_zero_event_denominators"],"n_allocations":len(result["allocations"])}))
if __name__=="__main__":main()
