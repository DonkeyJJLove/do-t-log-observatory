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
