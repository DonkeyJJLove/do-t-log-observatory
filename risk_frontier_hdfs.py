"""Post-hoc risk/cost diagnostics from published HDFS held-out artifacts.

This is a diagnostic of already-opened TEST evidence, not a new validation.
It never selects a deployable policy or tunes against a future holdout.
"""
from __future__ import annotations
import csv
import gzip
import math
from collections import Counter, defaultdict
from pathlib import Path


def load_rows(evidence_dir: Path):
    with gzip.open(evidence_dir / "hdfs-predictions.csv.gz", "rt", newline="", encoding="utf-8") as f:
        predictions = {row["unit"]: row for row in csv.DictReader(f)}
    with gzip.open(evidence_dir / "hdfs-key.csv.gz", "rt", newline="", encoding="utf-8") as f:
        key = {row["unit"]: row for row in csv.DictReader(f)}
    if len(predictions) != len(key) or predictions.keys() != key.keys():
        raise ValueError("prediction_key_join_mismatch")
    return [(predictions[u], int(key[u]["label"])) for u in sorted(predictions, key=int)]


def confusion(rows, predictor):
    tp = fp = tn = fn = 0
    for row, y in rows:
        d = int(predictor(row))
        if d and y: tp += 1
        elif d: fp += 1
        elif y: fn += 1
        else: tn += 1
    positives, negatives = tp + fn, tn + fp
    return {"n": len(rows), "tp": tp, "fp": fp, "tn": tn, "fn": fn,
            "fpr": fp / negatives if negatives else None,
            "fnr": fn / positives if positives else None,
            "ber": ((fp / negatives) + (fn / positives)) / 2 if positives and negatives else None}


def binomial_cdf_at(k: int, n: int, p: float) -> float:
    if p <= 0: return 1.0
    if p >= 1: return 1.0 if k >= n else 0.0
    return math.fsum(math.comb(n, j) * p**j * (1-p)**(n-j) for j in range(k + 1))


def analyze(evidence_dir: Path, q_values=(0.63, 0.755)):
    rows = load_rows(evidence_dir)
    groups = defaultdict(list)
    for row, y in rows:
        groups[(int(row["v4"]), int(row["v8"]))].append((row, y))
    group_results = {}
    for (v4, v8), subset in sorted(groups.items()):
        c = Counter()
        for row, y in subset:
            a, b = int(row["v8"]), int(row["v24"])
            c["v8_errors"] += a != y
            c["v24_errors"] += b != y
            c["v8_to_v24_corrected"] += a != y and b == y
            c["v8_to_v24_regressed"] += a == y and b != y
            c["positive_labels"] += y == 1
            c["negative_labels"] += y == 0
        group_results[f"v4_{v4}_v8_{v8}"] = {"n": len(subset), **dict(c)}

    l1 = confusion(rows, lambda r: int(r["v8"]) if r["v4"] == r["v8"] else int(r["v24"]))
    v8 = confusion(rows, lambda r: int(r["v8"]))
    v24 = confusion(rows, lambda r: int(r["v24"]))
    l1_reads = sum(int(r["read"]) for r, _ in rows)
    full_reads = sum(int(r["available"]) for r, _ in rows)
    quiet = groups.get((0, 0), [])
    quiet_positive = sum(y for _, y in quiet)
    quiet_negative = len(quiet) - quiet_positive
    quiet_v24_false_positives = sum(int(r["v24"]) == 1 and y == 0 for r, y in quiet)
    quiet_extra_reads = sum(max(0, int(r["available"]) - int(r["read"])) for r, _ in quiet)
    total_positive = sum(y for _, y in rows)
    total_negative = len(rows) - total_positive
    max_misses_for_fnr_10 = math.floor(0.10 * total_positive)
    # Diagnostic random extension only: route a label-independent fraction q of
    # the observed (v4,v8)=(0,0) group to the 24-event model.
    stochastic = []
    for q in q_values:
        expected_fn = quiet_positive * (1-q)
        base_fp = l1["fp"]
        expected_fp = base_fp + q * quiet_v24_false_positives
        expected_reads = l1_reads + q * quiet_extra_reads
        stochastic.append({
            "q": q,
            "expected_fn_on_this_fixed_test_set": expected_fn,
            "expected_fp_on_this_fixed_test_set": expected_fp,
            "expected_fnr": expected_fn / total_positive,
            "expected_fpr": expected_fp / total_negative,
            "expected_ber": (expected_fn / total_positive + expected_fp / total_negative) / 2,
            "expected_reads": expected_reads,
            "expected_read_reduction_vs_full": 1 - expected_reads / full_reads,
            "probability_fnr_le_10pct_conditional_on_fixed_test_labels": binomial_cdf_at(
                max_misses_for_fnr_10, quiet_positive, 1-q),
        })

    return {
        "status": "POST_HOC_DIAGNOSTIC_ON_ALREADY_OPENED_HDFS_TEST_NOT_VALIDATION",
        "units": len(rows), "positive_labels": total_positive, "negative_labels": total_negative,
        "published_policy_metrics_recomputed": {"l1_disagreement_route": l1, "v8": v8, "v24": v24},
        "reads": {"l1": l1_reads, "full": full_reads, "saved_by_l1": full_reads-l1_reads},
        "early_vote_strata": group_results,
        "quiet_stratum": {"pattern": "v4=0 and v8=0", "n": len(quiet),
                          "positive_labels": quiet_positive, "negative_labels": quiet_negative,
                          "extra_reads_to_full_per_stratum": quiet_extra_reads,
                          "v24_false_positives": quiet_v24_false_positives},
        "random_extension_sensitivity_analysis": stochastic,
        "interpretation": [
            f"The binary early-vote pair does not distinguish {quiet_positive} positive labels from {quiet_negative} negative labels in its quiet stratum.",
            "A deterministic policy using only that pair must either stop for the whole stratum or extend the whole stratum.",
            "Random extension estimates are conditional on this already-opened test set and are not calibrated population guarantees.",
            "The next useful sensor must add within-stratum information; no security or OpenTelemetry advantage is established."
        ],
    }


def main():
    root = Path(__file__).resolve().parent
    print(__import__("json").dumps(analyze(root / "evidence"), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
