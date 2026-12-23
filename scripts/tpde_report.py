#!/usr/bin/env python3
"""Summarize tpde.py CSVs. Usage: tpde_report.py data/raw_tpde_*.csv

Per repo and metric: each arm's median and interquartile range, then median paired ratios (A / B at the same trial and
edit number) with a 95% bootstrap interval that resamples whole trials, because edits of one trial are not independent.
"""
import csv, random, re, statistics as st, sys
from collections import defaultdict

PAIRS = [("main_tpde", "main_llvm"), ("pr_tpde", "pr_llvm"), ("pr_llvm", "main_llvm"), ("main_llvm", "nightly_llvm"), ("pr_tpde", "nightly_llvm")]
N_BOOT = 5000
rng = random.Random(0)
samples = defaultdict(dict)  # (repo, metric, arm) -> {(rep, edit number): value}
failures = []
for path in sys.argv[1:]:
    for _, repo, arm, rep, metric, value, _ in csv.reader(open(path)):
        if metric.endswith("_rc") and value != "0":
            failures.append((repo, arm, rep, metric, value))
        m = re.fullmatch(r"(cold|edit_leaf|edit_wide|edit_code)(?:_(\d+))?_(ms|cpu_s|maxrss_mb)", metric)
        if m:
            samples[repo, f"{m[1]}_{m[3]}", arm][int(rep), int(m[2] or 0)] = float(value)

for repo, metric in sorted({k[:2] for k in samples}):
    arms = {a: v for (r, m, a), v in samples.items() if (r, m) == (repo, metric)}
    print(f"\n{repo} {metric}")
    for arm in sorted(arms):
        xs = list(arms[arm].values())
        q = st.quantiles(xs, n=4) if len(xs) > 1 else xs * 3
        print(f"  {arm:13s} median {st.median(xs):9.1f}  IQR {q[0]:.1f}-{q[2]:.1f}  n={len(xs)}")
    for a, b in PAIRS:
        if a not in arms or b not in arms:
            continue
        by_rep = defaultdict(list)
        for key in arms[a].keys() & arms[b].keys():
            by_rep[key[0]].append(arms[a][key] / arms[b][key])
        trials = list(by_rep.values())
        boots = sorted(st.median(sum(rng.choices(trials, k=len(trials)), [])) for _ in range(N_BOOT))
        print(f"  {a}/{b}: x{st.median(sum(trials, [])):.3f} [{boots[int(.025 * N_BOOT)]:.3f}, {boots[int(.975 * N_BOOT)]:.3f}] over {len(trials)} trials (edit_code: edits)")
print("\nnonzero exit codes:", failures or "none")
