# Public HDFS evidence: limit of the early binary gate

**Status:** post-hoc diagnostic on the already opened HDFS TEST artifacts in `do-t-log-observatory`. This is not a new held-out evaluation or an R21 qualification result. The script reads only the committed prediction and key files; it does not refit a policy.

## Reproduced observation

The checked-in HDFS TEST contains 14,312 units (221 positive, 14,091 negative). Replaying the published L1 disagreement route gives 117,591 reads out of 219,037 available (46.31% fewer), 25 false positives and 59 false negatives. The full 24-event head has 103 false positives and no false negatives.

The routing stratum that blocks a quality-preserving deterministic reduction is `v4=0, v8=0`: 13,718 units, including 59 positive and 13,659 negative labels. The later `v24` head corrects all 59 missed positives but changes 82 formerly correct negatives into false alarms. All units in the stratum have the same two early binary outputs, so a deterministic rule that observes only `(v4,v8)` cannot choose different actions for the rare positive cases and the normal cases. Extending the entire stratum brings total L1 reads to 218,977 and removes the 59 misses, leaving only 60 reads saved on this TEST. Stopping for the entire stratum preserves read savings but keeps the 26.70% false-negative rate.

This is an information limit of the two stored binary outputs, not proof that the raw log contains no useful distinction. It gives the next experiment a specific target: find a separately measured, scope-bound feature that distinguishes positive from normal cases inside that stratum before paying for the long window. The committed prediction file does not include continuous head probabilities or raw per-unit features, so it cannot test such a gate.

## Random extension sensitivity, not a result claim

For context only, the script calculates what happens if a label-independent random fraction of the quiet stratum is extended to `v24`. With `q=0.63`, the fixed TEST labels imply expected FNR 9.88%, FPR 0.54%, BER 5.21% and 17.15% fewer reads than full. Yet conditional probability of observing at most 22 misses among the 59 known positive labels is only 57.60%. At `q=0.755`, those conditional figures are FNR 6.54%, FPR 0.62%, BER 3.58% and 11.37% fewer reads, with 99.03% probability of at most 22 misses *conditional on these already opened labels*. The latter is not a confidence guarantee for a new population, not an independent trial, and not an advantage over a randomized baseline. The labels were used for this post-hoc analysis.

## Reproduction

Run from the repository root:

```bash
python -m unittest discover -s tests -p 'test_risk_frontier_hdfs.py' -v
python risk_frontier_hdfs.py
```

The analysis verifies its main counts against the published per-unit evidence. It intentionally does not rewrite the preregistered protocol, model, or official score files. Do not treat the randomized sensitivity table as a selected policy or include it in the final R21 holdout.
