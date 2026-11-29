#!/usr/bin/env python3
"""Turn benchmark CSVs into the tables, plots and numbers needed for the Phase 1 plan.

  python3 scripts/analyze.py --bench results/bench.csv --dir results

Reads : results/bench.csv (from bench.py) and results/perfile_<label>.csv
Writes: results/analysis/summary.md       baseline table (median/min/max, throughput, memory)
        results/analysis/plan_inputs.md   measured numbers to paste into docs/PHASE1_PLAN.md
        results/analysis/*.png            stage breakdown, size histogram, size-vs-time scatter

Everything here is computed from YOUR measurements. The Amdahl table and the load-balance
table are PREDICTIONS (model / simulation from per-file baseline timings), and are labelled so.
"""
import argparse, csv, glob, os, statistics
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ap = argparse.ArgumentParser()
ap.add_argument("--bench", default="results/bench.csv")
ap.add_argument("--dir", default="results")
ap.add_argument("--perfile", default=None, help="per_file CSV to use for the size/imbalance analysis")
ap.add_argument("--procs", nargs="+", type=int, default=[2, 4, 6, 8, 12])
a = ap.parse_args()
out = os.path.join(a.dir, "analysis"); os.makedirs(out, exist_ok=True)

# ---------- load bench rows, group by label ----------
rows = list(csv.DictReader(open(a.bench)))
groups = {}
for r in rows:
    groups.setdefault(r["label"], []).append(r)
num = lambda rs, k: [float(r[k]) for r in rs]
med = lambda rs, k: statistics.median(num(rs, k))
order = sorted(groups, key=lambda l: med(groups[l], "t_total"))
stages = ["t_index", "t_read", "t_opcode", "t_byte", "t_sparse", "t_df", "t_tfidf", "t_select"]

# ---------- summary table ----------
L = ["# Baseline timing summary (sequential)\n",
     "| Config | Files | Disk MB | Binary MB | Runs | Median T (s) | Min (s) | Max (s) | Throughput (MB/s of binary) | Peak RSS (MB) |",
     "|---|---|---|---|---|---|---|---|---|---|"]
for l in order:
    g = groups[l]; t = num(g, "t_total")
    binmb = float(g[0]["bin_bytes"]) / 1e6
    L.append("| %s | %s | %.1f | %.1f | %d | %.3f | %.3f | %.3f | %.2f | %.0f |" % (
        l, g[0]["files"], float(g[0]["disk_bytes"]) / 1e6, binmb, len(g),
        statistics.median(t), min(t), max(t), binmb / statistics.median(t), med(g, "peak_rss_mb")))
cold = [l for l in order if any(int(r.get("cold", 0)) for r in groups[l])]
L.append("\nTimed region: list parsing through feature selection (output writing excluded). "
         "Warm-up runs discarded unless noted. Cold-cache configs: %s.\n" % (", ".join(cold) or "none"))
open(os.path.join(out, "summary.md"), "w").write("\n".join(L))
print("\n".join(L))

# ---------- stage breakdown & Amdahl ----------
big = order[-1]                       # largest/slowest config drives the plan
g = groups[big]
T = med(g, "t_total")
st = {k: med(g, k) for k in stages}
loop = st["t_read"] + st["t_opcode"] + st["t_byte"] + st["t_sparse"]
post = st["t_df"] + st["t_tfidf"] + st["t_select"]
f_now = (st["t_index"] + post) / T
f_par = st["t_index"] / T
pct = lambda x: 100.0 * x / T

fig, ax = plt.subplots(figsize=(8, 4))
bottom = np.zeros(len(order))
for k in stages:
    vals = np.array([med(groups[l], k) for l in order])
    ax.bar(order, vals, bottom=bottom, label=k[2:]); bottom += vals
ax.set_ylabel("seconds (median)"); ax.set_title("Sequential stage breakdown"); ax.legend(fontsize=7)
plt.xticks(rotation=30, ha="right"); plt.tight_layout(); plt.savefig(os.path.join(out, "stage_breakdown.png"), dpi=150); plt.close()

amdahl = lambda f, p: 1.0 / (f + (1 - f) / p)

# ---------- per-file analysis (size distribution, size-vs-time, load balance simulation) ----------
pfile = a.perfile
if not pfile:
    cands = glob.glob(os.path.join(a.dir, "perfile_*.csv"))
    pfile = max(cands, key=lambda p: sum(1 for _ in open(p))) if cands else None
size = tcost = None
corr = None
sim_rows = []
if pfile:
    pf = list(csv.DictReader(open(pfile)))
    size = np.array([float(r["bin_bytes"]) for r in pf])
    tcost = np.array([float(r["t_read"]) + float(r["t_opcode"]) + float(r["t_byte"]) + float(r["t_sparse"]) for r in pf])
    rank = lambda x: np.argsort(np.argsort(x)).astype(float)
    if len(size) > 2 and size.std() > 0 and tcost.std() > 0:
        corr = float(np.corrcoef(rank(size), rank(tcost))[0, 1])           # Spearman
    fig, ax = plt.subplots(1, 2, figsize=(10, 4))
    ax[0].hist(size / 1e6, bins=30); ax[0].set_xlabel("binary size (MB)"); ax[0].set_ylabel("files")
    ax[0].set_title("File size distribution")
    ax[1].scatter(size / 1e6, tcost, s=8); ax[1].set_xscale("log"); ax[1].set_yscale("log")
    ax[1].set_xlabel("binary size (MB)"); ax[1].set_ylabel("per-file time (s)")
    ax[1].set_title("Per-file time vs size" + (" (Spearman %.2f)" % corr if corr is not None else ""))
    plt.tight_layout(); plt.savefig(os.path.join(out, "size_distribution_and_cost.png"), dpi=150); plt.close()

    def imbalance(assign, p):                       # loads in ACTUAL measured seconds
        loads = np.zeros(p)
        for i, r in enumerate(assign):
            loads[r] += tcost[i]
        return loads.max() / loads.mean()

    n = len(size)
    for p in a.procs:
        if p > n:
            continue
        block = np.minimum((np.arange(n) * p) // n, p - 1)                   # contiguous equal counts
        rr = np.arange(n) % p                                                # round robin
        lpt = np.zeros(n, dtype=int); sl = np.zeros(p)                        # LPT by SIZE
        for i in np.argsort(-size):
            r = int(sl.argmin()); lpt[i] = r; sl[r] += size[i]
        dyn = np.zeros(n, dtype=int); dl = np.zeros(p)                        # greedy on actual time, list order
        for i in range(n):
            r = int(dl.argmin()); dyn[i] = r; dl[r] += tcost[i]
        sim_rows.append((p, imbalance(block, p), imbalance(rr, p), imbalance(lpt, p), imbalance(dyn, p)))

# ---------- plan_inputs.md ----------
P = ["# Measured inputs for the Phase 1 refined plan",
     "(auto-generated from %s; configuration used for the breakdown: **%s**)\n" % (a.bench, big),
     "## Where the time goes (median of %d runs, %s)\n" % (len(g), big),
     "| Stage | Seconds | % of total |", "|---|---|---|"]
for k in stages:
    P.append("| %s | %.3f | %.1f%% |" % (k[2:], st[k], pct(st[k])))
P.append("| **total** | **%.3f** | 100%% |\n" % T)
P += ["- Per-file loop (read + opcode + byte + sparse): %.1f%% of runtime." % pct(loop),
      "- Read/convert (I/O + hex-dump parsing): %.1f%%; opcode (Capstone + hashing): %.1f%%; byte n-grams: %.1f%%." % (
          pct(st["t_read"]), pct(st["t_opcode"]), pct(st["t_byte"])),
      "- Post-loop stages (document frequency, TF-IDF, selection): %.1f%%; indexing: %.1f%%." % (pct(post), pct(st["t_index"])),
      "- Serial fraction if post-loop stages stay serial: f = %.3f.  If they are parallelised: f = %.3f (indexing only)." % (f_now, f_par),
      "- Peak memory: %.0f MB; throughput: %.2f MB/s of binary data.\n" % (med(g, "peak_rss_mb"), float(g[0]["bin_bytes"]) / 1e6 / T),
      "## Predicted Amdahl limits (MODEL, not measurements)\n",
      "| p | Max speedup, post-loop serial | Max speedup, post-loop parallelised |", "|---|---|---|"]
for p in [1] + a.procs:
    P.append("| %d | %.2f | %.2f |" % (p, amdahl(f_now, p), amdahl(f_par, p)))
lim_par = ("%.1fx" % (1 / f_par)) if f_par >= 0.005 else "no meaningful limit (indexing is below 0.5% of runtime; real limits will come from I/O, communication and load imbalance)"
P.append("\nAsymptotic limits: %.1fx (post-loop serial); %s (post-loop parallelised)." % (1 / f_now, lim_par))
P.append("The Amdahl model ignores communication, I/O saturation and load imbalance, so measured speedups should fall below it.")
if size is not None:
    P += ["\n## Workload irregularity (%s, %d files)\n" % (os.path.basename(pfile), len(size)),
          "- Binary size: min %.3f MB, median %.3f MB, mean %.3f MB, max %.3f MB (max/median = %.1fx)." % (
              size.min() / 1e6, np.median(size) / 1e6, size.mean() / 1e6, size.max() / 1e6,
              size.max() / max(np.median(size), 1)),
          "- Largest 10%% of files hold %.1f%% of all bytes." % (100 * np.sort(size)[::-1][:max(1, len(size) // 10)].sum() / size.sum()),
          "- Spearman correlation between file size and per-file time: **%s**." % ("%.3f" % corr if corr is not None else "n/a")]
    if sim_rows:
        P += ["\n## Predicted load imbalance (SIMULATION from measured per-file times; 1.00 = perfect)\n",
              "Imbalance = (busiest rank's time) / (mean rank time). Not an MPI run.\n",
              "| p ranks | static block | round-robin | LPT by size | dynamic (greedy on actual time) |", "|---|---|---|---|---|"]
        for p, b, r, l, d in sim_rows:
            P.append("| %d | %.2f | %.2f | %.2f | %.2f |" % (p, b, r, l, d))
open(os.path.join(out, "plan_inputs.md"), "w").write("\n".join(P) + "\n")
print("\n" + "\n".join(P))
print("\nwritten to", out)
