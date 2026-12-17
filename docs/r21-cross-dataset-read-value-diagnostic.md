# R21 cross-dataset read-value diagnostic

Status: development diagnostic only. This is not a preregistered or blind confirmation. The HDFS public TEST results have already been examined in earlier R21 work, and the BGL assets and historical scores are public. The BGL run checks whether the current procedure behaves differently on another frozen dataset; it cannot establish independent generalization or a breakthrough.

The runner accepts `--site hdfs` or `--site bgl`. It loads that site's frozen observer, source archive digest, role assignments, and prepared arrays, then fits the extension-value models on the first 60% of TUNE and chooses thresholds on the remaining 40%. The historical TEST is scored only after tuning, but because its outcomes have previously been available to the project, every TEST result remains post-hoc development evidence.

The workflow runs the same code and pinned environment for both datasets and retains separate artifacts. Interpret the results against the matched random-extension and bounded-batch controls. A lower error score alone is insufficient: compare FNR, FPR, BER, query share, reads, latency proxy, and the 64/256 event batch results. In prior HDFS bounded-batch diagnostics, the learned ranker did not beat matched random selection; this is a known negative result that must remain visible.

A confirmatory claim requires a new, sealed holdout not used in feature design, threshold selection, or prior score inspection; a frozen protocol and code digest; matched controls; and repeated operational-scale trials. Until then this study reports engineering diagnostics, including negative outcomes, rather than a performance claim.

## Run 13 diagnostic observation

GitHub Actions run 13 completed both matrix jobs successfully (commit `de2e068bc43914301bec0f3912e6de164113a4a3`). It retained separate HDFS and BGL result artifacts.

On BGL, TUNE contained 7,285 units. The frozen observer baseline had BER 30.01%, FNR 59.52%, and FPR 0.486%. Neither the margin gate nor utility/context gate found a threshold satisfying the preregistered point gates on validation. The historical TEST was therefore not evaluated by a selected gate. This is a failure to transfer the current rule to BGL, not evidence that BGL is intrinsically harder or that another method cannot work.

On HDFS, the fixed-budget global-batch diagnostic scored BER 2.50%, FNR 4.52%, FPR 0.475%, and mean 12.85 reads against the 8.22-read baseline. This apparent global-batch gain is not operationally robust: at bounded batch sizes 64 and 256, the learned ranker's BER was 4.99% and 5.22%, while matched random controls averaged 4.56% and 4.73%, respectively. The ranker failed to beat random in both comparisons. At batch size 16, FNR was 10.41%, above the 10% point gate. These results do not establish practical advantage.

The 64/256-batch wait proxy is based only on event timestamps and excludes ingest, computation, and scheduling delay. Historical TEST data were already inspected, so none of these numbers is an independent confirmation.

## Run 23: stage-threshold and transfer follow-up

The same CI run completed all three jobs successfully: [run 23](https://github.com/DonkeyJJLove/do-t-log-observatory/actions/runs/50123901756). It used a 14-point threshold grid per prefix (4, 8, 24 events) and selected the triple on the first 60% of HDFS TUNE only.

On HDFS, thresholds (0.05, 0.01, 0.20) met the point gates on the later TUNE portion: BER 1.98%, FNR 3.08%, FPR 0.88%, mean 15.95 reads. On the already inspected historical TEST, they yielded BER 5.29%, FNR 9.50%, FPR 1.09%, and mean 13.24 reads. At the same query share, the matched random control averaged BER 4.28% across 1,000 draws (5th–95th percentiles 3.00%–5.70%). The tuned thresholds therefore did not beat random selection and spent substantially more reads than the baseline. This is not a breakthrough.

For BGL, no triple passed the fixed gates on the fit portion of TUNE, so the later TUNE and TEST were not used to score a thresholded policy. For Hadoop, the archive has 55 units, all in TEST and none in TUNE. The frozen HDFS observer predicted all 55 as positive: 44 true positives and 11 false positives (FPR 100%), while reading 8 of 24 events per unit. That is a descriptive cross-dataset failure, not a basis for threshold adjustment.

All three sources and all TEST labels in this repository have been publicly available or previously inspected. These outcomes help reject weak variants and shape the next experiment; they do not qualify a performance claim. The next valid confirmation needs a genuinely unseen and sealed dataset with a frozen observer and preregistered read budget.

## Run 25: confidence-bound gate

[Run 25](https://github.com/DonkeyJJLove/do-t-log-observatory/actions/runs/50125326358) passed the workflow and unit-test steps on HDFS, BGL, and Hadoop. The additional gate requires one-sided 95% Wilson upper bounds of FPR ≤3%, FNR ≤10%, and BER ≤10%, plus sensitivity lower bound ≥90%.

BGL still has no feasible prefix-threshold triple on the fit portion of TUNE. HDFS has one, but it requires querying 95.1% of units on the fit partition (mean 16.43 reads) and 94.5% on the later TUNE partition (mean 18.54 reads). Thus the confidence-aware rule satisfies the statistical point-quality constraints only by approaching full reads; it does not demonstrate an efficient monitoring advantage. This selected conservative triple was not scored on TEST.

The earlier, cheaper HDFS stage-threshold triple remains inferior to its matched random control on historical TEST. None of the tested threshold variants establishes a breakthrough. The next experiment must evaluate a frozen policy on a genuinely new stream with labels withheld until the run is complete; repeated tuning on these public datasets will not establish independence.
