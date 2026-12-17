"""Prospective sensitivity to sample-size design assumptions, NOT measured power.
Exact binomial gate marginals. Quality pair uses exact conditional McNemar and
effect threshold, excludes BCa. No assumptions of independence between gates.
"""
import json,math
from pathlib import Path
import numpy as np
from scipy.stats import beta,binom

def max_errors(n,limit,alpha=.01):
    lo,hi=-1,n
    while hi-lo>1:
        k=(lo+hi)//2
        upper=1. if k==n else beta.ppf(1-alpha,k+1,n-k)
        if upper<=limit:lo=k
        else:hi=k
    return lo

def marginal(n,limit,p):
    k=max_errors(n,limit)
    return {"n_issued_or_independent":n,"max_errors":k,"hypothetical_true_rate":p,
            "pass_probability":float(binom.cdf(k,n,p)) if k>=0 else 0.}

def quality(n,plus,minus):
    """Sum across discordant pair count; given count, candidate wins binomial."""
    q=plus+minus
    m=np.arange(n+1);mass=binom.pmf(m,n,q)
    k_effect=np.ceil((m+math.ceil(n*.10-1e-10))/2).astype(int)
    # Exact one-sided test: smallest k such that P(Bin(m,.5)>=k)<=.01.
    k_mcnemar=binom.isf(.01,m,.5).astype(int)+1
    k=np.maximum(k_effect,k_mcnemar)
    conditional=binom.sf(k-1,m,plus/q)
    return float(np.sum(mass*conditional))

def analyze():
    n_values=[459,600,800,1000,1500,2000,3000,4000,5000]
    return {"status":"PLANNING_ASSUMPTIONS_NOT_EXPERIMENTAL_RESULT",
      "notes":["true rates and discordance are hypothetical, not estimated from D14-D19",
        "issued class denominators are not the total number of sessions",
        "quality probability includes effect and McNemar only, not BCa or other gates",
        "gate events are correlated; do not multiply marginals to estimate joint power",
        "freeze sample size, split and analysis before label release"],
      "paired_error_deterioration":[marginal(n,.01,p) for n in n_values for p in (.001,.002,.003,.005)],
      "fpr":[marginal(n,.03,p) for n in (152,300,600,1000,1500) for p in (.005,.01,.02)],
      "fnr":[marginal(n,.10,p) for n in (44,100,200,400,800) for p in (.02,.04,.06)],
      "quality_pair":[{"n":n,"candidate_only_correct_probability":plus,"reference_only_correct_probability":minus,
           "expected_gain_pp":round(100*(plus-minus),6),"pass_probability_effect_and_mcnemar_only":quality(n,plus,minus)}
         for n in n_values for plus,minus in ((.20,.10),(.225,.075),(.25,.05),(.325,.175))]}
if __name__=="__main__":
    print(json.dumps(analyze(),sort_keys=True,indent=2))
