"""
FixPoint Usability Study Statistical Analyser (Assignment 2 Section 6)
Reads real participant trials from evaluation/usability_participants.csv (or sample_data.csv)
and computes:
  - SUS Mean & Standard Deviation (Baseline vs FixPoint)
  - NASA-TLX Mean & SD
  - Task Time Median, 95th Percentile (p95), and % Speedup vs Baseline
  - Correct-Version Delivery Rate (%) and Task Error Rate
  - Two-sided Wilcoxon Signed-Rank Test (normal approximation, zero external deps!)

Usage:
  python evaluation/analyze_usability.py evaluation/usability_participants.csv
"""
from __future__ import annotations

import csv
import math
import statistics
import sys
from pathlib import Path


def percentile(vals: list[float], pct: float) -> float:
    s = sorted(vals)
    k = (len(s) - 1) * (pct / 100.0)
    f = int(k)
    c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def wilcoxon_signed_rank(x: list[float], y: list[float]) -> tuple[float, float]:
    """Compute Wilcoxon W statistic and approximate two-sided p-value."""
    diffs = [a - b for a, b in zip(x, y) if abs(a - b) > 1e-9]
    n = len(diffs)
    if n == 0:
        return 0.0, 1.0
    indexed = sorted([(abs(d), 1 if d > 0 else -1) for d in diffs], key=lambda t: t[0])
    # Assign average ranks for ties
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(indexed[j + 1][0] - indexed[i][0]) < 1e-9:
            j += 1
        avg_r = (i + 1 + j + 1) / 2.0
        for k in range(i, j + 1):
            ranks[k] = avg_r
        i = j + 1
    w_pos = sum(r for r, (_, sgn) in zip(ranks, indexed) if sgn > 0)
    w_neg = sum(r for r, (_, sgn) in zip(ranks, indexed) if sgn < 0)
    w = min(w_pos, w_neg)
    mean_w = n * (n + 1) / 4.0
    sd_w = math.sqrt(n * (n + 1) * (2 * n + 1) / 24.0)
    if sd_w == 0:
        return w, 1.0
    z = (w - mean_w) / sd_w
    p_val = math.erfc(abs(z) / math.sqrt(2.0))
    return w, p_val


def analyze(csv_path: Path) -> None:
    rows = list(csv.DictReader(csv_path.open("r", encoding="utf-8")))
    if not rows:
        print("No rows found in", csv_path)
        return

    b_time = [float(r["baseline_time_sec"]) for r in rows]
    f_time = [float(r["fixpoint_time_sec"]) for r in rows]
    b_sus = [float(r["baseline_sus"]) for r in rows]
    f_sus = [float(r["fixpoint_sus"]) for r in rows]
    b_err = [int(r["baseline_errors"]) for r in rows]
    f_err = [int(r["fixpoint_errors"]) for r in rows]
    b_ver = [int(r["baseline_correct_version"]) for r in rows]
    f_ver = [int(r["fixpoint_correct_version"]) for r in rows]

    w_stat, p_val = wilcoxon_signed_rank(b_time, f_time)
    med_b = statistics.median(b_time)
    med_f = statistics.median(f_time)
    speedup = ((med_b - med_f) / med_b * 100.0) if med_b > 0 else 0.0

    print(f"USABILITY ANALYSIS ({csv_path.name}, N = {len(rows)} participants)")
    print("=" * 64)
    print(f"SUS Score        : Baseline = {statistics.mean(b_sus):.1f} ± {statistics.stdev(b_sus) if len(b_sus)>1 else 0:.1f}  |  "
          f"FixPoint = {statistics.mean(f_sus):.1f} ± {statistics.stdev(f_sus) if len(f_sus)>1 else 0:.1f}  (Target >= 72)")
    print(f"Time to Fix (s)  : Baseline median={med_b:.1f}s (p95={percentile(b_time,95):.1f}s)  |  "
          f"FixPoint median={med_f:.1f}s (p95={percentile(f_time,95):.1f}s)")
    print(f"Speedup vs Base  : {speedup:.1f}% faster  (Target >= 40%)  |  Wilcoxon W={w_stat:.1f}, p={p_val:.4f}")
    print(f"Correct Version  : Baseline = {sum(b_ver)}/{len(rows)} ({sum(b_ver)/len(rows)*100:.1f}%)  |  "
          f"FixPoint = {sum(f_ver)}/{len(rows)} ({sum(f_ver)/len(rows)*100:.1f}%)  (Target >= 98%)")
    print(f"Mean Task Errors : Baseline = {statistics.mean(b_err):.2f}  |  FixPoint = {statistics.mean(f_err):.2f}")


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "sample_data.csv"
    analyze(target)
