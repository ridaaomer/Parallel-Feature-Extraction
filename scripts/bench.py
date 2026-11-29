#!/usr/bin/env python3
"""Run an extractor several times on one list and record every run.

  python3 scripts/bench.py --exe build/seq --list results/lists/list_100MB.tsv \
        --label seq-100MB --runs 5 --out results/bench.csv

The extractor must print one 'STATS key=value ...' line (seq does). Every run is appended
to the CSV; a median/min/max summary is printed. Use --drop-caches for cold-cache runs
(needs sudo; if it fails the run is still done but flagged as warm).
"""
import argparse, csv, os, shutil, statistics, subprocess, sys, time

ap = argparse.ArgumentParser()
ap.add_argument("--exe", required=True)
ap.add_argument("--list", required=True)
ap.add_argument("--label", required=True, help="name for this configuration, e.g. seq-100MB")
ap.add_argument("--runs", type=int, default=5)
ap.add_argument("--warmup", type=int, default=1, help="warm-up runs discarded (ignored with --drop-caches)")
ap.add_argument("--mode", default="both")
ap.add_argument("--k", type=int, default=20000)
ap.add_argument("--out", default="results/bench.csv")
ap.add_argument("--workdir", default="results/_run")
ap.add_argument("--drop-caches", action="store_true")
ap.add_argument("--extra", nargs=argparse.REMAINDER, default=[], help="extra args for the executable")
a = ap.parse_args()

def drop_caches():
    r = subprocess.run("sync; sudo -n sh -c 'echo 3 > /proc/sys/vm/drop_caches'", shell=True,
                       capture_output=True)
    return r.returncode == 0

def one_run(i):
    cold = False
    if a.drop_caches:
        cold = drop_caches()
        if not cold:
            print("  warning: could not drop caches (need passwordless sudo); run is WARM", file=sys.stderr)
    t = time.perf_counter()
    p = subprocess.run([a.exe, "--list", a.list, "--out", a.workdir, "--mode", a.mode,
                        "--k", str(a.k)] + a.extra, capture_output=True, text=True)
    wall = time.perf_counter() - t
    if p.returncode != 0:
        sys.exit("run failed:\n" + p.stderr)
    line = [l for l in p.stdout.splitlines() if l.startswith("STATS ")][-1]
    d = dict(kv.split("=", 1) for kv in line[6:].split())
    d["process_wall"] = "%.6f" % wall
    d["cold"] = int(cold)
    return d

os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
for _ in range(0 if a.drop_caches else a.warmup):
    one_run(-1)
rows = [one_run(i) for i in range(a.runs)]
for i, r in enumerate(rows):
    print("  run %d: t_total=%s s  (loop %s s)  checksum=%s" % (i + 1, r["t_total"], r["t_loop"], r["checksum"]))
if len({r["checksum"] for r in rows}) != 1:
    print("WARNING: checksum differs between runs - output is not deterministic!")

new = not os.path.exists(a.out)
with open(a.out, "a", newline="") as f:
    keys = ["label", "run", "host_time"] + list(rows[0].keys())
    w = csv.DictWriter(f, fieldnames=keys)
    if new:
        w.writeheader()
    for i, r in enumerate(rows):
        w.writerow({"label": a.label, "run": i + 1, "host_time": time.strftime("%Y-%m-%d %H:%M:%S"), **r})

# keep the per-file timings of the last run (used for the size-vs-time and load-balance analysis)
pf = os.path.join(a.workdir, "per_file.csv")
if os.path.exists(pf):
    shutil.copy(pf, os.path.join(os.path.dirname(a.out) or ".", "perfile_%s.csv" % a.label))

tt = [float(r["t_total"]) for r in rows]
print("%s: median %.3f s  min %.3f  max %.3f  (n=%d)  files=%s  disk_MB=%.1f" % (
    a.label, statistics.median(tt), min(tt), max(tt), len(tt), rows[0]["files"],
    int(rows[0]["disk_bytes"]) / 1e6))
