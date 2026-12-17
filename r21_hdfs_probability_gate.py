"""Development study: tune an early-read margin gate on HDFS, then score later TEST.

Uses the already published HDFS source and frozen observer. Raw leaf scores are
not calibrated probabilities. Existing public TEST outcomes have been examined
in earlier work, so this run is development evidence only, not a fresh R21
qualification.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np


def confusion(y, pred):
    y=np.asarray(y,dtype=bool); pred=np.asarray(pred,dtype=bool)
    tp=int(np.sum(y & pred)); fp=int(np.sum(~y & pred)); tn=int(np.sum(~y & ~pred)); fn=int(np.sum(y & ~pred))
    positives=tp+fn; negatives=tn+fp
    fpr=fp/negatives if negatives else None
    fnr=fn/positives if positives else None
    return {"n":int(len(y)),"tp":tp,"fp":fp,"tn":tn,"fn":fn,
            "fpr":fpr,"fnr":fnr,"ber":((fpr+fnr)/2 if fpr is not None and fnr is not None else None),
            "sensitivity":(1-fnr if fnr is not None else None)}


def route(p4,p8,p24,base_reads,available,model_threshold,margin_cut):
    p4=np.asarray(p4); p8=np.asarray(p8); p24=np.asarray(p24)
    v4=p4>=model_threshold; v8=p8>=model_threshold; v24=p24>=model_threshold
    margin=np.minimum(np.abs(p4-model_threshold),np.abs(p8-model_threshold))
    query=(v4!=v8) | (margin<=margin_cut)
    decision=np.where(query,v24,v8).astype(bool)
    reads=np.where(query,np.asarray(available),np.asarray(base_reads))
    return decision,reads,query


def utility_features(p4,p8,model_threshold):
    p4=np.asarray(p4); p8=np.asarray(p8)
    return np.column_stack((p4,p8,np.abs(p4-model_threshold),np.abs(p8-model_threshold),
                            np.abs(p4-p8),(p4>=model_threshold).astype(float),
                            (p8>=model_threshold).astype(float),np.minimum(p4,p8),np.maximum(p4,p8)))


def route_utility(p4,p8,p24,base_reads,available,model_threshold,gain,cut):
    p4=np.asarray(p4);p8=np.asarray(p8);p24=np.asarray(p24)
    v4=p4>=model_threshold;v8=p8>=model_threshold;v24=p24>=model_threshold
    query=(v4!=v8)|(np.asarray(gain)>=cut)
    decision=np.where(query,v24,v8).astype(bool)
    reads=np.where(query,np.asarray(available),np.asarray(base_reads))
    return decision,reads,query


def tune_margin(y,p4,p8,p24,base_reads,available,model_threshold):
    margins=np.minimum(np.abs(p4-model_threshold),np.abs(p8-model_threshold))
    grid=np.unique(np.r_[np.quantile(margins,np.linspace(0,1,201)),np.inf])
    feasible=[]
    for cut in grid:
        pred,reads,_=route(p4,p8,p24,base_reads,available,model_threshold,float(cut))
        cm=confusion(y,pred)
        if cm["fpr"]<=.03 and cm["fnr"]<=.10 and cm["ber"]<=.10 and cm["sensitivity"]>=.90:
            feasible.append((float(np.mean(reads)),cm["ber"],cm["fpr"],float(cut),cm))
    if not feasible:
        return None
    mean_reads,ber,fpr,cut,cm=min(feasible,key=lambda z:(z[0],z[1],z[2],z[3]))
    return {"margin_cut":cut,"metrics":cm,"mean_reads":mean_reads,
            "selection_rule":"minimum TUNE mean reads among candidates meeting FPR<=3%, FNR<=10%, BER<=10%, sensitivity>=90%"}


def tune_utility(y,p4,p8,p24,base_reads,available,model_threshold,gain):
    gains=np.asarray(gain)
    grid=np.unique(np.r_[np.quantile(gains,np.linspace(0,1,201)),np.inf])
    feasible=[]
    for cut in grid:
        pred,reads,_=route_utility(p4,p8,p24,base_reads,available,model_threshold,gains,float(cut))
        cm=confusion(y,pred)
        if cm["fpr"]<=.03 and cm["fnr"]<=.10 and cm["ber"]<=.10 and cm["sensitivity"]>=.90:
            feasible.append((float(np.mean(reads)),cm["ber"],cm["fpr"],float(cut),cm))
    if not feasible: return None
    mean_reads,ber,fpr,cut,cm=min(feasible,key=lambda z:(z[0],z[1],z[2],z[3]))
    return {"gain_cut":cut,"metrics":cm,"mean_reads":mean_reads,
            "selection_rule":"minimum validation mean reads among candidates meeting FPR<=3%, FNR<=10%, BER<=10%, sensitivity>=90%"}


def matched_random_extension(y,p4,p8,p24,base_reads,available,model_threshold,query_share,
                             repeats=1000,seed=20261217):
    """Post-hoc control: same number of extensions, randomize only agreeing votes."""
    p4=np.asarray(p4); p8=np.asarray(p8); p24=np.asarray(p24)
    y=np.asarray(y,dtype=bool); base_reads=np.asarray(base_reads); available=np.asarray(available)
    v4=p4>=model_threshold; v8=p8>=model_threshold; v24=p24>=model_threshold
    disagreement=v4!=v8
    forced=int(disagreement.sum())
    total=int(round(float(query_share)*len(y)))
    extra=max(0,total-forced)
    agreement_ix=np.flatnonzero(~disagreement)
    if extra>len(agreement_ix):
        raise ValueError("matched random extension exceeds agreeing-vote population")
    rng=np.random.default_rng(seed)
    scores=[]; reads=[]
    for _ in range(repeats):
        query=disagreement.copy()
        if extra:
            query[rng.choice(agreement_ix,size=extra,replace=False)]=True
        pred=np.where(query,v24,v8)
        scores.append(confusion(y,pred))
        reads.append(float(np.mean(np.where(query,available,base_reads))))
    bers=np.array([x["ber"] for x in scores])
    fnrs=np.array([x["fnr"] for x in scores])
    fprs=np.array([x["fpr"] for x in scores])
    return {"repeats":repeats,"seed":seed,"query_share":total/len(y),
            "ber_mean":float(bers.mean()),"ber_p05":float(np.quantile(bers,.05)),
            "ber_p95":float(np.quantile(bers,.95)),"fnr_mean":float(fnrs.mean()),
            "fpr_mean":float(fprs.mean()),"mean_reads":float(np.mean(reads)),
            "gate_ber_beats_random_share":None}


def oracle_extension_frontier(y,p4,p8,p24,base_reads,available,model_threshold,
                              query_shares=(.10,.25,.50,.75,1.0)):
    """Label-aware, non-deployable upper bound for selecting agreeing-vote extensions."""
    y=np.asarray(y,dtype=bool);p4=np.asarray(p4);p8=np.asarray(p8);p24=np.asarray(p24)
    base_reads=np.asarray(base_reads);available=np.asarray(available)
    v4=p4>=model_threshold;v8=p8>=model_threshold;v24=p24>=model_threshold
    forced=v4!=v8
    eligible=np.flatnonzero(~forced)
    gain=(v24==y).astype(int)-(v8==y).astype(int)
    extra=np.maximum(0,available-base_reads)
    # Prefer changes that correct a label, then neutral changes; within each class
    # of action prefer extensions with lower observed read cost.
    order=eligible[np.lexsort((eligible,extra[eligible],-gain[eligible]))]
    frontier=[]
    for share in query_shares:
        total=max(int(forced.sum()),int(round(float(share)*len(y))))
        count=min(len(order),max(0,total-int(forced.sum())))
        query=forced.copy();query[order[:count]]=True
        pred=np.where(query,v24,v8)
        reads=np.where(query,available,base_reads)
        frontier.append({"requested_query_share":float(share),"actual_query_share":float(query.mean()),
                         "queries":int(query.sum()),"metrics":confusion(y,pred),
                         "mean_reads":float(np.mean(reads))})
    query=forced|( (~forced)&(gain>0) )
    pred=np.where(query,v24,v8);reads=np.where(query,available,base_reads)
    return {"status":"LABEL_AWARE_ORACLE_UPPER_BOUND_NOT_DEPLOYABLE",
            "forced_disagreements":int(forced.sum()),"eligible_agreeing":int((~forced).sum()),
            "beneficial_agreeing_extensions":int(((~forced)&(gain>0)).sum()),
            "harmful_agreeing_extensions":int(((~forced)&(gain<0)).sum()),
            "no_harm_query_all_beneficial":{"query_share":float(query.mean()),
                "metrics":confusion(y,pred),"mean_reads":float(np.mean(reads))},
            "frontier":frontier}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(cache:Path, workdir:Path, output:Path):
    # Imports are deferred so unit tests can exercise routing without data downloads.
    from prepare import prepare
    from observer import Observer
    root=Path(__file__).resolve().parent
    prepared=workdir/"prepared"; prepared.mkdir(parents=True,exist_ok=True)
    prepare(cache,prepared,"hdfs")
    freeze=json.loads((root/"models/hdfs-freeze.json").read_text())
    model_path=root/"models"/("hdfs-"+freeze["selected"]["family"]+".json")
    if sha(model_path)!=freeze["observers"][freeze["selected"]["family"]]:
        raise ValueError("frozen_observer_digest_mismatch")
    model=Observer(json.loads(model_path.read_text()))
    with np.load(prepared/"hdfs.npz") as raw, np.load(prepared/"hdfs-key.npz") as key:
        token,time,roles=raw["token"],raw["time"],key["role"]
        tune_ix=np.flatnonzero(roles==1); test_ix=np.flatnonzero(roles==2)
        threshold=float(freeze["selected"]["threshold"])
        # The gate features use only the first 4 and 8 available trace positions.
        def stage_arrays(ix):
            tok,tm=token[ix],time[ix]
            return (model.probability(0,tok[:,:4],tm[:,:4]),
                    model.probability(1,tok[:,:8],tm[:,:8]),
                    model.probability(2,tok[:,:24],tm[:,:24]),
                    (tok>0).sum(axis=1))
        from evaluate import run_policy
        def baseline(ix):
            pred,_,_,reads=run_policy(model,token[ix],time[ix])
            return pred,reads
        p4t,p8t,p24t,avail_t=stage_arrays(tune_ix); base_t,reads_t=baseline(tune_ix)
        y_t=key["y"][tune_ix]
        chosen=tune_margin(y_t,p4t,p8t,p24t,reads_t,avail_t,threshold)
        # Chronological split inside TUNE: fit read-value model on its first 60%,
        # select only a query cutoff on the later 40%.
        split=max(1,int(len(tune_ix)*.60))
        from sklearn.tree import DecisionTreeRegressor
        x_t=utility_features(p4t,p8t,threshold)
        v4t=p4t>=threshold;v8t=p8t>=threshold;v24t=p24t>=threshold
        utility_target=(v24t==y_t).astype(float)-(v8t==y_t).astype(float)
        utility_model=DecisionTreeRegressor(max_leaf_nodes=8,min_samples_leaf=100,random_state=20261217)
        utility_model.fit(x_t[:split],utility_target[:split])
        utility_score=utility_model.predict(x_t[split:])
        utility_chosen=tune_utility(y_t[split:],p4t[split:],p8t[split:],p24t[split:],
                                    reads_t[split:],avail_t[split:],threshold,utility_score)
        result={"study":"R21-HDFS-MARGIN-GATE","status":"DEVELOPMENT_ONLY_HISTORICAL_TEST_PREVIOUSLY_OPENED",
                "source_archive_sha256":json.loads((root/"sources.json").read_text())["hdfs"]["sha256"],
                "observer_file_sha256":sha(model_path),"selected_observer":freeze["selected"],
                "score_semantics":"raw decision-tree leaf positive-class frequencies; not probability-calibrated",
                "tune":{"n":int(len(tune_ix)),"baseline":confusion(y_t,base_t),"selected_gate":chosen,
                        "utility_model":{"train_n":split,"validation_n":int(len(tune_ix)-split),
                            "train_gain_counts":{str(v):int((utility_target[:split]==v).sum()) for v in (-1.,0.,1.)},
                            "tree":{"max_leaf_nodes":8,"min_samples_leaf":100,"random_state":20261217},
                            "validation_gate":utility_chosen}},
                "test":"NOT_EVALUATED_NO_TUNE_GATE"}
        if chosen is not None:
            p4e,p8e,p24e,avail_e=stage_arrays(test_ix); base_e,reads_e=baseline(test_ix)
            pred,reads,queried=route(p4e,p8e,p24e,reads_e,avail_e,threshold,chosen["margin_cut"])
            y=key["y"][test_ix]
            random_control=matched_random_extension(y,p4e,p8e,p24e,reads_e,avail_e,threshold,
                                                    float(np.mean(queried)))
            random_control["gate_ber_beats_random_share"]=bool(confusion(y,pred)["ber"]<random_control["ber_mean"])
            oracle=oracle_extension_frontier(y,p4e,p8e,p24e,reads_e,avail_e,threshold)
            utility_test=None
            if utility_chosen is not None:
                p4u,p8u,p24u,avail_u=stage_arrays(test_ix); base_u,reads_u=baseline(test_ix)
                utility_score_test=utility_model.predict(utility_features(p4u,p8u,threshold))
                pred_u,reads_u_gate,query_u=route_utility(p4u,p8u,p24u,reads_u,avail_u,threshold,
                                                          utility_score_test,utility_chosen["gain_cut"])
                rand_u=matched_random_extension(y,p4u,p8u,p24u,reads_u,avail_u,threshold,float(np.mean(query_u)))
                rand_u["gate_ber_beats_random_share"]=bool(confusion(y,pred_u)["ber"]<rand_u["ber_mean"])
                utility_test={"metrics":confusion(y,pred_u),"mean_reads":float(np.mean(reads_u_gate)),
                              "query_share":float(np.mean(query_u)),"matched_random_extension":rand_u}
            result["test"]={"n":int(len(test_ix)),"baseline":confusion(y,base_e),
                "selected_gate":confusion(y,pred),"mean_reads":float(np.mean(reads)),
                "baseline_mean_reads":float(np.mean(reads_e)),"full_mean_available":float(np.mean(avail_e)),
                "query_share":float(np.mean(queried)),"matched_random_extension":random_control,
                "oracle_upper_bound":oracle,
                "utility_gate":utility_test,
                "status":"POST_HOC_DEVELOPMENT_DIAGNOSTIC_NOT_INDEPENDENT_QUALIFICATION"}
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(result,sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps(result,sort_keys=True,separators=(",",":")),flush=True)
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--cache",type=Path,required=True)
    parser.add_argument("--workdir",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    run(args.cache.resolve(),args.workdir.resolve(),args.output.resolve())

if __name__=="__main__":
    main()
