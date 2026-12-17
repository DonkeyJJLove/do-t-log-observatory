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


def prefix_context_features(token,time,p4,p8,model_threshold,origin_ms):
    """Early observable content, cadence and clock context through event eight."""
    token=np.asarray(token)[:,:8]; time=np.asarray(time)[:,:8]
    present=token>0; count=present.sum(axis=1)
    code=np.maximum(token.astype(np.int64)-1,0)
    action=code//128; symbol=code%32
    actions=np.column_stack([((action==j)&present).sum(axis=1) for j in range(16)])/8.
    symbols=np.column_stack([((symbol==j)&present).sum(axis=1) for j in range(32)])/8.
    valid=present[:,1:]&present[:,:-1]
    gaps=np.diff(time,axis=1)
    gap_bin=np.searchsorted([0,1,10,100,1000,10000,60000,600000],gaps,side="left")
    gap_hist=np.column_stack([((gap_bin==j)&valid).sum(axis=1) for j in range(9)])/7.
    transition=(code[:,:-1]*31+code[:,1:])%32
    transition_hist=np.column_stack([((transition==j)&valid).sum(axis=1) for j in range(32)])/7.
    last=time[np.arange(len(time)),np.maximum(count-1,0)]
    duration=np.maximum(0,last-time[:,0])
    elapsed_hours=np.maximum(0,(time[:,0]-origin_ms)/3_600_000.)
    clock_hour=((time[:,0]//3_600_000)%24)*2*np.pi/24
    scalar=np.column_stack((count/8.,np.log1p(duration)/18.,np.log1p(elapsed_hours),
                            np.sin(clock_hour),np.cos(clock_hour)))
    return np.column_stack((utility_features(p4,p8,model_threshold),actions,symbols,
                            transition_hist,gap_hist,scalar))


def rank_value_audit(score,gain,shares=(.01,.05,.10)):
    """Post-hoc ranking diagnostic against oracle action-value labels."""
    score=np.asarray(score);gain=np.asarray(gain)
    order=np.argsort(-score,kind="stable");total_benefits=int((gain>0).sum())
    rows=[]
    for share in shares:
        k=max(1,int(np.ceil(float(share)*len(score))))
        chosen=gain[order[:k]]
        hits=int((chosen>0).sum());harm=int((chosen<0).sum())
        rows.append({"query_share":float(k/len(score)),"queries":k,"beneficial":hits,"harmful":harm,
                     "benefit_precision":hits/k,"benefit_recall":hits/total_benefits if total_benefits else None,
                     "net_gain":hits-harm})
    return {"status":"POST_HOC_LABEL_AWARE_RANKING_EVALUATION","total_beneficial":total_benefits,
            "total_harmful":int((gain<0).sum()),"top_k":rows}


def fit_value_ranker(features,gain):
    """Estimate beneficial and harmful extension events separately, then rank net value."""
    from sklearn.ensemble import RandomForestClassifier
    gain=np.asarray(gain)
    params=dict(n_estimators=300,max_depth=6,min_samples_leaf=40,max_features="sqrt",
                class_weight="balanced_subsample",random_state=20261217,n_jobs=1)
    benefit=RandomForestClassifier(**params).fit(features,(gain>0).astype(int))
    harm=RandomForestClassifier(**params).fit(features,(gain<0).astype(int))
    return benefit,harm,params


def predict_net_value(models,features):
    benefit,harm,_=models
    return benefit.predict_proba(features)[:,1]-harm.predict_proba(features)[:,1]


def route_utility(p4,p8,p24,base_reads,available,model_threshold,gain,cut):
    p4=np.asarray(p4);p8=np.asarray(p8);p24=np.asarray(p24)
    v4=p4>=model_threshold;v8=p8>=model_threshold;v24=p24>=model_threshold
    query=(v4!=v8)|(np.asarray(gain)>=cut)
    decision=np.where(query,v24,v8).astype(bool)
    reads=np.where(query,np.asarray(available),np.asarray(base_reads))
    return decision,reads,query


def ranked_gate_frontier(y,p4,p8,p24,base_reads,available,model_threshold,score,
                         query_shares=(.05,.10,.15,.20,.25,.30,.40,.50,.75,1.0)):
    """Use only score to choose extensions; labels are used only for reported metrics."""
    y=np.asarray(y,dtype=bool);p4=np.asarray(p4);p8=np.asarray(p8);p24=np.asarray(p24)
    base_reads=np.asarray(base_reads);available=np.asarray(available);score=np.asarray(score)
    v4=p4>=model_threshold;v8=p8>=model_threshold;v24=p24>=model_threshold
    forced=v4!=v8;eligible=np.flatnonzero(~forced)
    order=eligible[np.argsort(-score[eligible],kind="stable")]
    rows=[]
    for share in query_shares:
        total=max(int(forced.sum()),int(round(float(share)*len(y))))
        k=min(len(order),max(0,total-int(forced.sum())))
        query=forced.copy();query[order[:k]]=True
        pred=np.where(query,v24,v8);reads=np.where(query,available,base_reads)
        rows.append({"requested_query_share":float(share),"actual_query_share":float(query.mean()),
                     "queries":int(query.sum()),"metrics":confusion(y,pred),
                     "mean_reads":float(np.mean(reads))})
    return rows


def route_ranked(y,p4,p8,p24,base_reads,available,model_threshold,score,budget_share):
    """Fixed query budget: force disagreements, then spend remaining quota by score rank."""
    p4=np.asarray(p4);p8=np.asarray(p8);p24=np.asarray(p24);score=np.asarray(score)
    v4=p4>=model_threshold;v8=p8>=model_threshold;v24=p24>=model_threshold
    forced=v4!=v8;eligible=np.flatnonzero(~forced)
    total=max(int(forced.sum()),int(round(float(budget_share)*len(p4))))
    k=min(len(eligible),max(0,total-int(forced.sum())))
    order=eligible[np.argsort(-score[eligible],kind="stable")]
    query=forced.copy();query[order[:k]]=True
    pred=np.where(query,v24,v8).astype(bool)
    reads=np.where(query,np.asarray(available),np.asarray(base_reads))
    return pred,reads,query


def tune_ranked_budget(y,p4,p8,p24,base_reads,available,model_threshold,score):
    grid=np.linspace(.01,1.0,100)
    frontier=ranked_gate_frontier(y,p4,p8,p24,base_reads,available,model_threshold,score,grid)
    feasible=[row for row in frontier if row["metrics"]["fpr"]<=.03 and row["metrics"]["fnr"]<=.10
              and row["metrics"]["ber"]<=.10 and row["metrics"]["sensitivity"]>=.90]
    if not feasible: return None
    chosen=min(feasible,key=lambda r:(r["mean_reads"],r["metrics"]["ber"],r["metrics"]["fpr"],r["actual_query_share"]))
    return {"budget_share":chosen["actual_query_share"],"metrics":chosen["metrics"],
            "mean_reads":chosen["mean_reads"],"selection_rule":"minimum validation reads among fixed query budgets meeting point gates"}


def route_ranked_batches(p4,p8,p24,base_reads,available,model_threshold,score,
                         budget_share,ready_time,batch_size):
    """Rank only within each consecutive bounded batch; never inspect a later batch."""
    p4=np.asarray(p4);p8=np.asarray(p8);p24=np.asarray(p24);score=np.asarray(score)
    n=len(p4);v4=p4>=model_threshold;v8=p8>=model_threshold;v24=p24>=model_threshold
    query=np.zeros(n,dtype=bool);wait=np.zeros(n,dtype=float)
    for start in range(0,n,batch_size):
        stop=min(n,start+batch_size);ix=np.arange(start,stop)
        forced=v4[ix]!=v8[ix];eligible=ix[~forced]
        target=max(int(forced.sum()),int(round(float(budget_share)*len(ix))))
        k=min(len(eligible),max(0,target-int(forced.sum())))
        selected=eligible[np.argsort(-score[eligible],kind="stable")[:k]]
        query[ix[forced]]=True;query[selected]=True
        batch_ready=float(np.max(ready_time[ix]))
        wait[ix]=np.maximum(0.,batch_ready-np.asarray(ready_time)[ix])
    pred=np.where(query,v24,v8).astype(bool)
    reads=np.where(query,np.asarray(available),np.asarray(base_reads))
    return pred,reads,query,wait


def route_random_batches(p4,p8,p24,base_reads,available,model_threshold,
                         budget_share,batch_size,rng):
    p4=np.asarray(p4);p8=np.asarray(p8);p24=np.asarray(p24);n=len(p4)
    v4=p4>=model_threshold;v8=p8>=model_threshold;v24=p24>=model_threshold
    query=np.zeros(n,dtype=bool)
    for start in range(0,n,batch_size):
        stop=min(n,start+batch_size);ix=np.arange(start,stop);forced=v4[ix]!=v8[ix]
        eligible=ix[~forced];target=max(int(forced.sum()),int(round(float(budget_share)*len(ix))))
        k=min(len(eligible),max(0,target-int(forced.sum())))
        query[ix[forced]]=True
        if k: query[rng.choice(eligible,size=k,replace=False)]=True
    pred=np.where(query,v24,v8).astype(bool)
    reads=np.where(query,np.asarray(available),np.asarray(base_reads))
    return pred,reads,query


def matched_random_batch_control(y,p4,p8,p24,base_reads,available,model_threshold,
                                budget_share,batch_size,repeats=500,seed=20261217):
    rng=np.random.default_rng(seed);scores=[];reads=[]
    for _ in range(repeats):
        pred,cost,_=route_random_batches(p4,p8,p24,base_reads,available,
            model_threshold,budget_share,batch_size,rng)
        scores.append(confusion(y,pred));reads.append(float(np.mean(cost)))
    ber=np.array([v["ber"] for v in scores]);fnr=np.array([v["fnr"] for v in scores]);fpr=np.array([v["fpr"] for v in scores])
    return {"repeats":repeats,"seed":seed,"batch_size":batch_size,"budget_share":budget_share,
            "ber_mean":float(ber.mean()),"ber_p05":float(np.quantile(ber,.05)),
            "ber_p95":float(np.quantile(ber,.95)),"fnr_mean":float(fnr.mean()),
            "fpr_mean":float(fpr.mean()),"mean_reads":float(np.mean(reads))}


def evaluate_ranked_batches(y,p4,p8,p24,base_reads,available,model_threshold,score,
                            budget_share,ready_time,batch_sizes=(1,16,64,256,512,1024)):
    rows=[]
    for size in batch_sizes:
        pred,reads,query,wait=route_ranked_batches(p4,p8,p24,base_reads,available,
            model_threshold,score,budget_share,ready_time,size)
        rows.append({"batch_size":size,"metrics":confusion(y,pred),
            "query_share":float(query.mean()),"mean_reads":float(np.mean(reads)),
            "wait_proxy_seconds":{"p50":float(np.quantile(wait,.5)/1000),
                                   "p95":float(np.quantile(wait,.95)/1000),
                                   "max":float(np.max(wait)/1000)},
            "wait_proxy_definition":"from each unit's 8th-event timestamp to the latest 8th-event timestamp in its batch; excludes ingest, compute and scheduler latency"})
    return rows


def tune_batch_budget(y,p4,p8,p24,base_reads,available,model_threshold,score,ready_time,
                      batch_sizes=(16,64,256),budget_grid=None):
    """Choose one fixed quota that meets point gates in every TUNE batch size."""
    if budget_grid is None: budget_grid=np.linspace(.10,1.0,91)
    feasible=[]
    for share in budget_grid:
        rows=evaluate_ranked_batches(y,p4,p8,p24,base_reads,available,model_threshold,
                                     score,float(share),ready_time,batch_sizes)
        if all(r["metrics"]["fpr"]<=.03 and r["metrics"]["fnr"]<=.10 and
               r["metrics"]["ber"]<=.10 and r["metrics"]["sensitivity"]>=.90 for r in rows):
            feasible.append((float(np.mean([r["mean_reads"] for r in rows])),float(share),rows))
    if not feasible: return None
    mean_reads,share,rows=min(feasible,key=lambda r:(r[0],r[1]))
    return {"budget_share":share,"batch_sizes":list(batch_sizes),"mean_reads_across_batches":mean_reads,
            "validation_by_batch":rows,
            "selection_rule":"minimum mean reads with all point quality gates met at each configured TUNE batch size"}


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


def evaluate_stage_thresholds(y,p4,p8,p24,base_reads,available,thresholds):
    """Score three separately fixed prefix thresholds without test-label tuning."""
    t4,t8,t24=map(float,thresholds)
    v4=np.asarray(p4)>=t4; v8=np.asarray(p8)>=t8; v24=np.asarray(p24)>=t24
    disagree=v4!=v8
    pred=np.where(disagree,(v4.astype(int)+v8.astype(int)+v24.astype(int))>=2,v8)
    reads=np.where(disagree,np.asarray(available),np.asarray(base_reads))
    return {"thresholds":[t4,t8,t24],"metrics":confusion(y,pred),
            "mean_reads":float(np.mean(reads)),"query_share":float(np.mean(disagree))}


def tune_stage_thresholds(y,p4,p8,p24,base_reads,available,
                          grid=(.01,.025,.05,.075,.1,.15,.2,.25,.3,.4,.5,.6,.75,.9)):
    """Select per-prefix thresholds on a fit partition under fixed point gates."""
    from itertools import product
    feasible=[]
    for thresholds in product(grid,repeat=3):
        row=evaluate_stage_thresholds(y,p4,p8,p24,base_reads,available,thresholds)
        m=row["metrics"]
        if m["fpr"]<=.03 and m["fnr"]<=.10 and m["ber"]<=.10 and m["sensitivity"]>=.90:
            feasible.append(row)
    if not feasible:
        return None
    return min(feasible,key=lambda r:(r["mean_reads"],r["metrics"]["ber"],
                                      r["metrics"]["fpr"],r["thresholds"]))


def wilson_upper(success,total,z=1.6448536269514722):
    """One-sided 95% Wilson upper bound for a binomial proportion."""
    if total<=0: return None
    p=float(success)/int(total); z2=z*z
    den=1.+z2/total
    center=(p+z2/(2.*total))/den
    half=z*np.sqrt(p*(1.-p)/total+z2/(4.*total*total))/den
    return float(min(1.,center+half))


def stage_threshold_confidence(y,p4,p8,p24,base_reads,available,thresholds):
    row=evaluate_stage_thresholds(y,p4,p8,p24,base_reads,available,thresholds)
    m=row["metrics"]; negatives=m["tn"]+m["fp"]; positives=m["tp"]+m["fn"]
    upper_fpr=wilson_upper(m["fp"],negatives); upper_fnr=wilson_upper(m["fn"],positives)
    row["one_sided_95_wilson"]={"fpr_upper":upper_fpr,"fnr_upper":upper_fnr,
        "ber_upper":(upper_fpr+upper_fnr)/2. if None not in (upper_fpr,upper_fnr) else None,
        "sensitivity_lower":1.-upper_fnr if upper_fnr is not None else None}
    return row


def tune_stage_thresholds_confident(y,p4,p8,p24,base_reads,available,
        grid=(.01,.025,.05,.075,.1,.15,.2,.25,.3,.4,.5,.6,.75,.9)):
    """Select per-prefix thresholds whose one-sided 95% Wilson bounds meet all gates."""
    from itertools import product
    feasible=[]
    for thresholds in product(grid,repeat=3):
        row=stage_threshold_confidence(y,p4,p8,p24,base_reads,available,thresholds)
        m=row["one_sided_95_wilson"]
        if m["fpr_upper"]<=.03 and m["fnr_upper"]<=.10 and m["ber_upper"]<=.10 and m["sensitivity_lower"]>=.90:
            feasible.append(row)
    if not feasible: return None
    return min(feasible,key=lambda r:(r["mean_reads"],r["one_sided_95_wilson"]["ber_upper"],
                                      r["one_sided_95_wilson"]["fpr_upper"],r["thresholds"]))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(cache:Path, workdir:Path, output:Path, site="hdfs"): 
    # Imports are deferred so unit tests can exercise routing without data downloads.
    from prepare import prepare
    from observer import Observer
    root=Path(__file__).resolve().parent
    prepared=workdir/"prepared"; prepared.mkdir(parents=True,exist_ok=True)
    prepare(cache,prepared,site)
    # Hadoop is a transfer dataset for the frozen HDFS observer; BGL has its own freeze.
    model_site="hdfs" if site=="hadoop" else site
    freeze=json.loads((root/"models"/(model_site+"-freeze.json")).read_text())
    model_path=root/"models"/(model_site+"-"+freeze["selected"]["family"]+".json")
    if sha(model_path)!=freeze["observers"][freeze["selected"]["family"]]:
        raise ValueError("frozen_observer_digest_mismatch")
    model=Observer(json.loads(model_path.read_text()))
    with np.load(prepared/(site+".npz")) as raw, np.load(prepared/(site+"-key.npz")) as key:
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
        if site=="hadoop" and len(tune_ix)==0:
            # This archive has only 55 labeled application units and no TUNE role.
            # Score it as frozen zero-shot transfer; never fit thresholds on its labels.
            pred,reads=baseline(test_ix)
            y=key["y"][test_ix]
            available=(token[test_ix]>0).sum(axis=1)
            result={"study":"R21-HADOOP-FROZEN-HDFS-TRANSFER",
                "status":"HISTORICAL_TRANSFER_ONLY_NO_TUNE_SPLIT",
                "source_archive_sha256":json.loads((root/"sources.json").read_text())[site]["sha256"],
                "observer_site":model_site,"observer_file_sha256":sha(model_path),
                "selected_observer":freeze["selected"],
                "roles":{"tune":int(len(tune_ix)),"test":int(len(test_ix))},
                "test":{"n":int(len(test_ix)),"baseline":confusion(y,pred),
                    "mean_reads":float(np.mean(reads)),"mean_available":float(np.mean(available)),
                    "per_unit_reads":reads.astype(int).tolist(),
                    "warning":"all 55 units are historical TEST; descriptive transfer only"}}
            output.parent.mkdir(parents=True,exist_ok=True)
            output.write_text(json.dumps(result,sort_keys=True,indent=2,allow_nan=False)+"\\n",encoding="utf-8")
            print(json.dumps(result,sort_keys=True,separators=(",",":")),flush=True)
            return result
        def prefix_ready_time(ix):
            tok=token[ix];tm=time[ix];count=(tok>0).sum(axis=1)
            last=np.maximum(0,np.minimum(count,8)-1)
            return tm[np.arange(len(ix)),last]
        p4t,p8t,p24t,avail_t=stage_arrays(tune_ix); base_t,reads_t=baseline(tune_ix)
        y_t=key["y"][tune_ix]
        chosen=tune_margin(y_t,p4t,p8t,p24t,reads_t,avail_t,threshold)
        # Chronological split inside TUNE: fit read-value model on its first 60%,
        # select only a query cutoff on the later 40%.
        split=max(1,int(len(tune_ix)*.60))
        # Development diagnostic: fit distinct 4/8/24-event score thresholds on
        # the early TUNE segment, then test only once on its later segment.
        stage_threshold_fit=tune_stage_thresholds(y_t[:split],p4t[:split],p8t[:split],p24t[:split],
                                                  reads_t[:split],avail_t[:split])
        stage_threshold_validation=(evaluate_stage_thresholds(
            y_t[split:],p4t[split:],p8t[split:],p24t[split:],reads_t[split:],avail_t[split:],
            stage_threshold_fit["thresholds"]) if stage_threshold_fit is not None else None)
        confident_stage_threshold_fit=tune_stage_thresholds_confident(
            y_t[:split],p4t[:split],p8t[:split],p24t[:split],reads_t[:split],avail_t[:split])
        confident_stage_threshold_validation=(stage_threshold_confidence(
            y_t[split:],p4t[split:],p8t[split:],p24t[split:],reads_t[split:],avail_t[split:],
            confident_stage_threshold_fit["thresholds"]) if confident_stage_threshold_fit is not None else None)
        from sklearn.tree import DecisionTreeRegressor
        x_t=utility_features(p4t,p8t,threshold)
        v4t=p4t>=threshold;v8t=p8t>=threshold;v24t=p24t>=threshold
        utility_target=(v24t==y_t).astype(float)-(v8t==y_t).astype(float)
        utility_model=DecisionTreeRegressor(max_leaf_nodes=8,min_samples_leaf=100,random_state=20261217)
        utility_model.fit(x_t[:split],utility_target[:split])
        utility_score=utility_model.predict(x_t[split:])
        utility_chosen=tune_utility(y_t[split:],p4t[split:],p8t[split:],p24t[split:],
                                    reads_t[split:],avail_t[split:],threshold,utility_score)
        origin_ms=int(time[roles==0,0].min())
        x_context_t=prefix_context_features(token[tune_ix],time[tune_ix],p4t,p8t,threshold,origin_ms)
        value_models=fit_value_ranker(x_context_t[:split],utility_target[:split])
        value_score= predict_net_value(value_models,x_context_t[split:])
        value_chosen=tune_utility(y_t[split:],p4t[split:],p8t[split:],p24t[split:],
                                  reads_t[split:],avail_t[split:],threshold,value_score)
        value_budget=tune_ranked_budget(y_t[split:],p4t[split:],p8t[split:],p24t[split:],
                                        reads_t[split:],avail_t[split:],threshold,value_score)
        val_agree=(p4t[split:]>=threshold)==(p8t[split:]>=threshold)
        value_rank_validation=rank_value_audit(value_score[val_agree],utility_target[split:][val_agree])
        value_frontier_validation=ranked_gate_frontier(y_t[split:],p4t[split:],p8t[split:],p24t[split:],
            reads_t[split:],avail_t[split:],threshold,value_score)
        value_batch_validation=(evaluate_ranked_batches(y_t[split:],p4t[split:],p8t[split:],p24t[split:],
            reads_t[split:],avail_t[split:],threshold,value_score,value_budget["budget_share"],
            prefix_ready_time(tune_ix[split:])) if value_budget is not None else None)
        value_batch_budget=tune_batch_budget(y_t[split:],p4t[split:],p8t[split:],p24t[split:],
            reads_t[split:],avail_t[split:],threshold,value_score,prefix_ready_time(tune_ix[split:]))
        result={"study":"R21-"+site.upper()+"-READ-VALUE","status":"DEVELOPMENT_ONLY_HISTORICAL_TEST_PREVIOUSLY_OPENED",
                "source_archive_sha256":json.loads((root/"sources.json").read_text())[site]["sha256"],
                "observer_file_sha256":sha(model_path),"selected_observer":freeze["selected"],
                "score_semantics":"raw decision-tree leaf positive-class frequencies; not probability-calibrated",
                "tune":{"n":int(len(tune_ix)),"baseline":confusion(y_t,base_t),"selected_gate":chosen,
                        "stage_threshold_diagnostic":{"fit_n":split,"validation_n":int(len(tune_ix)-split),
                            "fit_selection":stage_threshold_fit,"validation":stage_threshold_validation,
                            "confidence_guard":{"fit_selection":confident_stage_threshold_fit,
                                "validation":confident_stage_threshold_validation,
                                "gate":"one-sided 95% Wilson upper FPR<=3%, upper FNR<=10%, upper BER<=10%; sensitivity lower>=90%"},
                            "status":"TUNE_INTERNAL_SPLIT_ONLY_NOT_APPLIED_TO_TEST"},
                        "utility_model":{"train_n":split,"validation_n":int(len(tune_ix)-split),
                            "train_gain_counts":{str(v):int((utility_target[:split]==v).sum()) for v in (-1.,0.,1.)},
                            "tree":{"max_leaf_nodes":8,"min_samples_leaf":100,"random_state":20261217},
                            "validation_gate":utility_chosen},
                        "context_value_ranker":{"train_n":split,"validation_n":int(len(tune_ix)-split),
                            "feature_count":int(x_context_t.shape[1]),"target_counts":{str(v):int((utility_target[:split]==v).sum()) for v in (-1.,0.,1.)},
                            "classifier":value_models[2],"validation_gate":value_chosen,
                            "validation_fixed_budget":value_budget,
                            "validation_value_ranking":value_rank_validation,
                            "validation_frontier":value_frontier_validation,
                            "validation_batch_frontier":value_batch_validation,
                            "validation_batch_budget":value_batch_budget}},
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
                "context_value_gate":None,
                "stage_threshold_diagnostic":(
                    {**evaluate_stage_thresholds(y,p4e,p8e,p24e,reads_e,avail_e,
                        stage_threshold_fit["thresholds"]),
                     "status":"POST_HOC_HISTORICAL_TEST_DIAGNOSTIC"}
                    if stage_threshold_fit is not None else None),
                "status":"POST_HOC_DEVELOPMENT_DIAGNOSTIC_NOT_INDEPENDENT_QUALIFICATION"}
            if value_chosen is not None:
                x_context_e=prefix_context_features(token[test_ix],time[test_ix],p4e,p8e,threshold,origin_ms)
                value_score_test=predict_net_value(value_models,x_context_e)
                pred_c,reads_c,query_c=route_utility(p4e,p8e,p24e,reads_e,avail_e,threshold,
                                                      value_score_test,value_chosen["gain_cut"])
                rand_c=matched_random_extension(y,p4e,p8e,p24e,reads_e,avail_e,threshold,float(np.mean(query_c)))
                rand_c["gate_ber_beats_random_share"]=bool(confusion(y,pred_c)["ber"]<rand_c["ber_mean"])
                gain_test=((p24e>=threshold)==y).astype(int)-((p8e>=threshold)==y).astype(int)
                agree_e=(p4e>=threshold)==(p8e>=threshold)
                result["test"]["context_value_gate"]={"metrics":confusion(y,pred_c),
                    "mean_reads":float(np.mean(reads_c)),"query_share":float(np.mean(query_c)),
                    "matched_random_extension":rand_c,
                    "value_ranking":rank_value_audit(value_score_test[agree_e],gain_test[agree_e]),
                    "ranked_frontier":ranked_gate_frontier(y,p4e,p8e,p24e,reads_e,avail_e,
                                                             threshold,value_score_test)}
            result["test"]["context_budget_gate"]=None
            if value_budget is not None:
                pred_b,reads_b,query_b=route_ranked(y,p4e,p8e,p24e,reads_e,avail_e,threshold,
                                                    value_score_test,value_budget["budget_share"])
                rand_b=matched_random_extension(y,p4e,p8e,p24e,reads_e,avail_e,threshold,float(np.mean(query_b)))
                rand_b["gate_ber_beats_random_share"]=bool(confusion(y,pred_b)["ber"]<rand_b["ber_mean"])
                result["test"]["context_budget_gate"]={"budget_share_from_validation":value_budget["budget_share"],
                    "metrics":confusion(y,pred_b),"mean_reads":float(np.mean(reads_b)),
                    "query_share":float(np.mean(query_b)),"matched_random_extension":rand_b}
                result["test"]["bounded_batch_frontier"]=evaluate_ranked_batches(y,p4e,p8e,p24e,
                    reads_e,avail_e,threshold,value_score_test,value_budget["budget_share"],
                    prefix_ready_time(test_ix))
                result["test"]["robust_batch_budget_gate"]=(evaluate_ranked_batches(y,p4e,p8e,p24e,
                    reads_e,avail_e,threshold,value_score_test,value_batch_budget["budget_share"],
                    prefix_ready_time(test_ix),tuple(value_batch_budget["batch_sizes"]))
                    if value_batch_budget is not None else None)
                if value_batch_budget is not None:
                    result["test"]["robust_batch_budget_share_from_tune"]=value_batch_budget["budget_share"]
                    by_size={r["batch_size"]:r for r in result["test"]["robust_batch_budget_gate"]}
                    controls=[]
                    for size in (64,256):
                        control=matched_random_batch_control(y,p4e,p8e,p24e,reads_e,avail_e,threshold,
                            value_batch_budget["budget_share"],size,repeats=500)
                        control["ranker_ber_beats_random_batch"]=bool(by_size[size]["metrics"]["ber"]<control["ber_mean"])
                        controls.append(control)
                    result["test"]["matched_random_batch_controls"]=controls
    if stage_threshold_fit is not None:
        stage_test=result["test"]["stage_threshold_diagnostic"]
        stage_random=matched_random_extension(y,p4e,p8e,p24e,reads_e,avail_e,threshold,
            stage_test["query_share"],repeats=1000,seed=20261218)
        stage_random["threshold_ber_beats_random_share"]=bool(
            stage_test["metrics"]["ber"]<stage_random["ber_mean"])
        stage_test["matched_random_extension"]=stage_random
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(result,sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps(result,sort_keys=True,separators=(",",":")),flush=True)
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--cache",type=Path,required=True)
    parser.add_argument("--workdir",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--site",choices=("hdfs","bgl","hadoop"),default="hdfs")
    args=parser.parse_args()
    run(args.cache.resolve(),args.workdir.resolve(),args.output.resolve(),args.site)

if __name__=="__main__":
    main()
