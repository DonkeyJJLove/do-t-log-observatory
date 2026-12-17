#!/usr/bin/env python3
"""R21 v0.3 numerical gate and fail-closed result verifier.

A numerical pass is NOT a scientific certification or authority to deploy:
external independent review of source/data custody and measurement evidence is
mandatory. Never infer independence from a hash or synthetic fixture.
"""
from __future__ import annotations
import argparse, hashlib, json, math
from datetime import datetime
from pathlib import Path
import numpy as np
import scipy
import manifest_validator
from scipy.stats import beta, binom, norm
from manifest_validator import validate_manifest, ARMS, BUDGET_KEYS, SHA256

CANDIDATE="r21_reinvestment"
BASELINES=("grouped_planner","otel_full_path")
ALPHA=.01
INTEGER_KEYS={"peak_rss_bytes","disk_read_bytes","disk_write_bytes","disk_io_ops","network_bytes",
              "source_reads","model_calls","model_input_tokens","model_output_tokens"}
RECORD_KEYS={"id","arm","cluster_id","input_sha256","sequence_sha256","input_grouping_sha256",
             "config_sha256","image_digest","commit","decision","decision_seconds","resources","measurement_evidence_sha256"}
def canonical(x):
    return (json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)+"\n").encode()
def digest(x):return hashlib.sha256(canonical(x)).hexdigest()
def file_sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()
def finite(x):return type(x) in (float,int) and math.isfinite(x) and x>=0
def hash_ok(x):return isinstance(x,str) and bool(SHA256.fullmatch(x))
def json_bytes(raw):
    def no_dupes(pairs):
        out={}
        for k,v in pairs:
            if k in out:raise ValueError("duplicate JSON key: "+k)
            out[k]=v
        return out
    def reject(s):raise ValueError("nonfinite JSON value: "+s)
    return json.loads(raw,object_pairs_hook=no_dupes,parse_constant=reject)
def read_json(p):return json_bytes(p.read_bytes())
def upper_zero_or_binomial(k,n,alpha=ALPHA):
    if not (isinstance(k,int) and isinstance(n,int) and 0<=k<=n):raise ValueError("invalid counts")
    if n==0:return None
    if k==n:return 1.
    return float(beta.ppf(1-alpha,k+1,n-k))
def paired_stats(plus,minus,n,seed,replicates=50_000):
    if any(type(x) is not int or x<0 for x in (plus,minus,n)) or plus+minus>n or n<2:raise ValueError("invalid paired counts")
    if replicates!=50_000:raise ValueError("frozen bootstrap replicates")
    ties=n-plus-minus
    point=(plus-minus)/n
    p=float(binom.sf(plus-1,plus+minus,.5)) if plus+minus else 1.
    # Multinomial counts exactly implement resampling n independent session
    # deltas (-1, 0, +1) with replacement. No window/record pseudo-replication.
    rng=np.random.default_rng(seed)
    bootstrap=rng.multinomial(n,[minus/n,ties/n,plus/n],size=replicates)
    delta=(bootstrap[:,2]-bootstrap[:,0])/n
    total=plus-minus
    jack=np.array([(total+1)/(n-1),total/(n-1),(total-1)/(n-1)])
    weights=np.array([minus,ties,plus])
    mean=float(jack@weights/n)
    diff=mean-jack
    variance=float((diff**2)@weights)
    lower=None;reason=None
    if variance<=0 or np.unique(delta).size<2:
        reason="degenerate_BCa"
    else:
        zprop=(np.sum(delta<point)+.5*np.sum(delta==point))/replicates
        if not 0<zprop<1:reason="unbounded_bias_correction"
        else:
            z0=float(norm.ppf(zprop));acc=float((diff**3)@weights/(6*variance**1.5))
            z=float(norm.ppf(ALPHA));denom=1-acc*(z0+z)
            if denom<=0:reason="unstable_BCa_transform"
            else:
                q=float(norm.cdf(z0+(z0+z)/denom))
                if not 0<q<1:reason="unbounded_BCa_quantile"
                else:lower=float(np.quantile(delta,q,method="linear"))
    return {"n":n,"candidate_only_correct":plus,"reference_only_correct":minus,"difference_pp":100*point,
            "mcnemar_exact_one_sided_p":p,"bca_lower_99_pp":None if lower is None else 100*lower,
            "bootstrap_replicates":replicates,"bootstrap_seed":seed,"inconclusive_reason":reason,
            "effect_pass":point>=.1-1e-12,"mcnemar_pass":p<=ALPHA,"bca_pass":lower is not None and lower>0}

def audit_units(manifest,index):
    if set(index)!={"units"} or not isinstance(index["units"],list):raise ValueError("unit index schema")
    if digest(index)!=manifest["dataset"]["grouping"]["split_exclusivity_evidence_sha256"]:raise ValueError("unit index hash mismatch")
    expected={sid:split for split in ("development","validation","final") for sid in manifest["dataset"][split]["ids"]}
    units={};clusters={}
    for x in index["units"]:
        if set(x)!={"id","split","cluster_id","input_sha256","sequence_sha256"}:raise ValueError("unit metadata fields")
        sid=x["id"];cluster=x["cluster_id"]
        if sid not in expected or sid in units or x["split"]!=expected[sid]:raise ValueError("unit ID or split mismatch")
        if not isinstance(cluster,str) or not cluster:raise ValueError("invalid cluster")
        if cluster in clusters:
            # Protocol's unit of inference is the independent cluster. The
            # strict interface requires exactly one row per cluster; repeats
            # must be reduced to the preregistered session before this gate.
            raise ValueError("cluster reuse; not one independent row per cluster")
        clusters[cluster]=sid
        if x["input_sha256"]!=manifest["dataset"]["checksums"][sid] or not hash_ok(x["sequence_sha256"]):raise ValueError("input pin")
        units[sid]=x
    if set(units)!=set(expected):raise ValueError("missing unit metadata")
    return units
def check_bundle(manifest,units,predictions,labels,split,evidence_reader,artifact_hash):
    expected=set(manifest["dataset"][split]["ids"])
    if set(predictions)!={"split","records"} or predictions["split"]!=split or not isinstance(predictions["records"],list):
        raise ValueError("prediction bundle schema")
    if set(labels)!={"split","labels"} or labels["split"]!=split or not isinstance(labels["labels"],dict) or set(labels["labels"])!=expected:
        raise ValueError("labels not exactly declared IDs")
    if any(type(v) is not int or v not in (0,1) for v in labels["labels"].values()):
        raise ValueError("unadjudicated or invalid label; no silent exclusion")
    caps=manifest["budget"]["per_session_caps"];deadline=manifest["execution"]["deadline_seconds"]
    seen={}
    for record in predictions["records"]:
        if set(record)!=RECORD_KEYS:raise ValueError("prediction row schema (labels must remain separate)")
        sid=record["id"];arm=record["arm"]
        if sid not in expected or arm not in ARMS or (sid,arm) in seen:raise ValueError("duplicate or unknown prediction")
        unit=units[sid];spec=manifest["arms"][arm]
        for field in ("cluster_id","input_sha256","sequence_sha256"):
            if record[field]!=unit[field]:raise ValueError("paired input/cluster mismatch:"+field)
        for field in ("input_grouping_sha256","config_sha256","image_digest","commit"):
            if record[field]!=spec[field]:raise ValueError("frozen arm mismatch:"+field)
        if not hash_ok(record["measurement_evidence_sha256"]):raise ValueError("measurement evidence hash absent")
        decision=record["decision"];ts=record["decision_seconds"];resources=record["resources"]
        if decision is not None and (type(decision) is not int or decision not in (0,1)):raise ValueError("invalid decision")
        if not isinstance(resources,dict) or set(resources)!=set(BUDGET_KEYS):raise ValueError("incomplete resource vector")
        for key,value in resources.items():
            if not finite(value) or (key in INTEGER_KEYS and type(value) is not int):raise ValueError("invalid resource:"+key)
        if decision is not None and (not finite(ts) or ts>resources["wall_seconds"]+1e-12):raise ValueError("invalid decision timestamp")
        if decision is None and ts is not None:raise ValueError("abstention must have no decision time")
        # A reported resource vector alone is not enough. Require the exact
        # hash-linked measurement summary and raw artifact to be available.
        hs=record["measurement_evidence_sha256"];raw=evidence_reader(hs)
        if hashlib.sha256(raw).hexdigest()!=hs:raise ValueError("measurement evidence hash mismatch")
        measurement=json_bytes(raw)
        if set(measurement)!={"id","arm","resources","decision_seconds","scope","raw_artifact_sha256"}:raise ValueError("measurement artifact schema")
        if (measurement["id"],measurement["arm"],measurement["resources"],measurement["decision_seconds"])!=(sid,arm,resources,ts):
            raise ValueError("measurement artifact disagrees with prediction")
        if not isinstance(measurement["scope"],str) or not measurement["scope"]:raise ValueError("measurement scope unspecified")
        rh=measurement["raw_artifact_sha256"]
        if not hash_ok(rh) or artifact_hash(rh)!=rh:raise ValueError("raw measurement evidence hash mismatch")
        violated=[key for key,v in resources.items() if v>caps[key]]
        late=decision is not None and ts>deadline
        y=labels["labels"][sid]
        seen[sid,arm]={"correct":int(decision==y and not violated and not late),"wrong":int(decision is not None and decision!=y),
             "prediction":decision,"label":y,"budget_violations":violated,"late":late,"decision_seconds":ts}
    if set(seen)!={(sid,arm) for sid in expected for arm in ARMS}:raise ValueError("missing paired prediction")
    return seen,sorted(expected)
def summarize(seen,ids,arm):
    rows=[seen[sid,arm] for sid in ids];n=len(rows)
    fp=sum(r["label"]==0 and r["prediction"]==1 for r in rows);fn=sum(r["label"]==1 and r["prediction"]==0 for r in rows)
    tp=sum(r["label"]==1 and r["prediction"]==1 for r in rows);tn=sum(r["label"]==0 and r["prediction"]==0 for r in rows)
    pos=sum(r["label"]==1 for r in rows);neg=n-pos;correct=sum(r["correct"] for r in rows)
    fpr=upper_zero_or_binomial(fp,fp+tn);fnr=upper_zero_or_binomial(fn,fn+tp)
    violations={key:sum(key in r["budget_violations"] for r in rows) for key in BUDGET_KEYS}
    latency=[r["decision_seconds"] for r in rows if r["prediction"] is not None]
    return {"n":n,"correct":correct,"correct_resolution_share":correct/n,"fp":fp,"fn":fn,"tp":tp,"tn":tn,
            "abstentions":n-fp-fn-tp-tn,"sensitivity_including_abstention":tp/pos if pos else None,
            "fpr_upper_99_issued":fpr,"fnr_upper_99_issued":fnr,
            "fpr_population":fp/neg if neg else None,"fnr_population":fn/pos if pos else None,
            "error_share_all":(fp+fn)/n,"error_share_issued":(fp+fn)/(fp+fn+tp+tn) if fp+fn+tp+tn else None,
            "budget_pass":not any(violations.values()),"budget_violations_by_dimension":violations,
            "late_decisions":sum(r["late"] for r in rows),
            "latency_seconds":{q:float(np.quantile(latency,v)) if latency else None for q,v in (("p50",.5),("p95",.95),("p99",.99))},
            "error_limits_pass":fpr is not None and fnr is not None and fpr<=.03 and fnr<=.10}
def summary_pin(manifest,by_arm,pred,labels):
    return {"validation_predictions_sha256":digest(pred),"validation_labels_sha256":digest(labels),
            "validation_metrics":{arm:{k:by_arm[arm][k] for k in ("correct_resolution_share","budget_pass","error_limits_pass")} for arm in BASELINES}}
def compare(seen,ids,reference,seed):
    plus=sum(seen[s,CANDIDATE]["correct"] and not seen[s,reference]["correct"] for s in ids)
    minus=sum(seen[s,reference]["correct"] and not seen[s,CANDIDATE]["correct"] for s in ids)
    adverse=sum(seen[s,CANDIDATE]["wrong"] and not seen[s,reference]["wrong"] for s in ids)
    beneficial=sum(seen[s,reference]["wrong"] and not seen[s,CANDIDATE]["wrong"] for s in ids)
    out=paired_stats(int(plus),int(minus),len(ids),seed)
    # Conservative exact upper bound. P(candidate-only error) dominates
    # P(candidate error)-P(reference error), irrespective of beneficial pairs.
    u=upper_zero_or_binomial(int(adverse),len(ids))
    out.update({"candidate_only_wrong":int(adverse),"reference_only_wrong":int(beneficial),
                "error_deterioration_pp":100*(adverse-beneficial)/len(ids),
                "error_deterioration_upper_99_pp":100*u,
                "error_deterioration_pass":u<=.01})
    return out
def utc(s):
    if not isinstance(s,str):raise ValueError("timestamp")
    t=datetime.fromisoformat(s.replace("Z","+00:00"))
    if t.tzinfo is None:raise ValueError("timestamp timezone")
    return t
def evaluate(manifest,index,val_pred,val_labels,final_pred,final_labels,commitment,custody,evidence_reader,artifact_hash):
    errors=validate_manifest(manifest)
    if errors:return {"status":"BLOCKED_MANIFEST","blockers":errors}
    if manifest["statistics"]["version"]!=scipy.__version__:raise ValueError("SciPy version differs from frozen manifest")
    if manifest["statistics"]["mcnemar_method"]!="exact_one_sided":raise ValueError("wrong McNemar method")
    if type(manifest["statistics"]["bootstrap_seed"]) is not int:raise ValueError("bootstrap seed")
    if not finite(manifest["execution"]["deadline_seconds"]) or manifest["execution"]["deadline_seconds"]<=0:raise ValueError("deadline")
    if not all(finite(v) and v>0 for v in manifest["budget"]["per_session_caps"].values()):raise ValueError("nonfinite budget caps")
    # Require explicit reproducible analyzer code pin in addition to the
    # existing v0.3 generic implementation path and version.
    if manifest["statistics"].get("gate_sha256")!=file_sha(Path(__file__)):raise ValueError("analyzer not pinned")
    if manifest["statistics"].get("validator_sha256")!=file_sha(Path(manifest_validator.__file__)):raise ValueError("manifest validator not pinned")
    units=audit_units(manifest,index)
    artifacts={v[k] for v in units.values() for k in ("input_sha256","sequence_sha256")}
    artifacts.add(manifest["dataset"]["label_arbiter"]["separation_evidence_sha256"])
    for sha in sorted(artifacts):
        if artifact_hash(sha)!=sha:raise ValueError("input/arbiter artifact hash mismatch")
    v,vids=check_bundle(manifest,units,val_pred,val_labels,"validation",evidence_reader,artifact_hash)
    vm={a:summarize(v,vids,a) for a in ARMS}
    pin=summary_pin(manifest,vm,val_pred,val_labels)
    if pin["validation_metrics"]!=manifest["competitor"]["validation_metrics"] or digest(pin)!=manifest["competitor"]["validation_summary_sha256"]:
        raise ValueError("validation metrics/commitment mismatch")
    eligible=[a for a in BASELINES if vm[a]["budget_pass"] and vm[a]["error_limits_pass"]]
    if not eligible:return {"status":"BLOCKED_NO_ELIGIBLE_VALIDATION_BASELINE","validation":vm}
    ref=min(eligible,key=lambda a:(-vm[a]["correct_resolution_share"],a))
    if ref!=manifest["competitor"]["selected_on_validation"]:raise ValueError("strongest validation baseline mismatch")
    required={"manifest_sha256","final_predictions_sha256","final_labels_sha256","custody_audit_sha256","predictions_sealed_at_utc","labels_released_at_utc"}
    if set(commitment)!=required:raise ValueError("custody commitment fields")
    if (commitment["manifest_sha256"]!=manifest["freeze"]["manifest_sha256"] or
        commitment["final_predictions_sha256"]!=digest(final_pred) or commitment["final_labels_sha256"]!=digest(final_labels) or
        commitment["custody_audit_sha256"]!=hashlib.sha256(custody).hexdigest()):
        raise ValueError("holdout/custody commitment mismatch")
    if not utc(manifest["freeze"]["frozen_at_utc"])<=utc(commitment["predictions_sealed_at_utc"])<utc(commitment["labels_released_at_utc"]):
        raise ValueError("invalid disclosure chronology")
    f,ids=check_bundle(manifest,units,final_pred,final_labels,"final",evidence_reader,artifact_hash)
    scores={a:summarize(f,ids,a) for a in ARMS}
    primary=compare(f,ids,ref,manifest["statistics"]["bootstrap_seed"])
    constraints={"candidate_budget":scores[CANDIDATE]["budget_pass"],"candidate_error":scores[CANDIDATE]["error_limits_pass"],
                 "reference_budget":scores[ref]["budget_pass"],"reference_error":scores[ref]["error_limits_pass"]}
    gates={**constraints,**{k:primary[k] for k in ("effect_pass","mcnemar_pass","bca_pass","error_deterioration_pass")}}
    status="NUMERICAL_PASS_REQUIRES_INDEPENDENT_REVIEW" if all(gates.values()) else "NUMERICAL_FAIL_OR_INCONCLUSIVE"
    return {"status":status,"selected_competitor":ref,"gates":gates,"validation":vm,"final":scores,"primary":primary,
            "secondary_vs_r20":compare(f,ids,"cycler_no_reinvestment",manifest["statistics"]["bootstrap_seed"]),
            "review_required":["independent label arbiter/custody, real session independence and provenance",
               "audit raw resource measurement evidence and complete process trees, transport, peak memory, no omitted costs",
               "frozen ordering, exclusions, no future input or label leakage, model/source independence, required ablative and operator studies",
               "a numerical result is not deployment authorization"]}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("bundle",type=Path);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    try:
        x=a.bundle
        result=evaluate(read_json(x/"manifest.json"),read_json(x/"unit-index.json"),
            read_json(x/"validation-predictions.json"),read_json(x/"validation-labels.json"),
            read_json(x/"final-predictions.json"),read_json(x/"final-labels.json"),
            read_json(x/"commitment.json"),(x/"custody-audit.txt").read_bytes(),
            lambda sha:(x/"evidence"/sha).read_bytes(),lambda sha:file_sha(x/"evidence"/sha))
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError) as e:
        result={"status":"BLOCKED_EVIDENCE_OR_SCHEMA","reason":str(e)}
    a.out.write_bytes(canonical(result));print(json.dumps({"status":result["status"],"gates":result.get("gates"),"reason":result.get("reason")},ensure_ascii=False))
    return 0 if result["status"]=="NUMERICAL_PASS_REQUIRES_INDEPENDENT_REVIEW" else 1
if __name__=="__main__":raise SystemExit(main())
