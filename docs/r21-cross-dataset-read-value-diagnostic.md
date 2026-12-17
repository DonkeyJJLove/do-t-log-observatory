# R21 cross-dataset read-value diagnostic

Status: development diagnostic only. This is not a preregistered or blind confirmation. The HDFS public TEST results have already been examined in earlier R21 work, and the BGL assets and historical scores are public. The BGL run checks whether the current procedure behaves differently on another frozen dataset; it cannot establish independent generalization or a breakthrough.

The runner accepts `--site hdfs` or `--site bgl`. It loads that site's frozen observer, source archive digest, role assignments, and prepared arrays, then fits the extension-value models on the first 60% of TUNE and chooses thresholds on the remaining 40%. The historical TEST is scored only after tuning, but because its outcomes have previously been available to the project, every TEST result remains post-hoc development evidence.

The workflow runs the same code and pinned environment for both datasets and retains separate artifacts. Interpret the results against the matched random-extension and bounded-batch controls. A lower error score alone is insufficient: compare FNR, FPR, BER, query share, reads, latency proxy, and the 64/256 event batch results. In prior HDFS bounded-batch diagnostics, the learned ranker did not beat matched random selection; this is a known negative result that must remain visible.

A confirmatory claim requires a new, sealed holdout not used in feature design, threshold selection, or prior score inspection; a frozen protocol and code digest; matched controls; and repeated operational-scale trials. Until then this study reports engineering diagnostics, including negative outcomes, rather than a performance claim.
