#!/usr/bin/env python3
"""Build reproducible corpus file lists for the benchmarks.

Input : a directory of samples (<Id>.bytes) and trainLabels.csv (columns: Id,Class).
Output: one list file per size, lines "<path>\t<label>\t<disk_bytes>".

The file order is shuffled once with a fixed seed and each list is a PREFIX of that shuffled
order, so smaller subsets are contained in larger ones and are identical on every run.
Sizes are given as total on-disk bytes (e.g. 20MB 100MB 400MB). Pick them by sequential
runtime after a few trial runs (aim: ~seconds, ~1 minute, several minutes).
"""
import argparse, csv, os, random, sys

def parse_size(s):
    s = s.strip().upper()
    for suf, mul in (("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10), ("B", 1)):
        if s.endswith(suf):
            return int(float(s[:-len(suf)]) * mul)
    return int(s)

ap = argparse.ArgumentParser()
ap.add_argument("--data", required=True, help="directory containing the .bytes files")
ap.add_argument("--labels", required=True, help="trainLabels.csv")
ap.add_argument("--sizes", nargs="+", required=True, help="e.g. 20MB 100MB 400MB")
ap.add_argument("--out", default="results/lists")
ap.add_argument("--seed", type=int, default=426)
ap.add_argument("--ext", default=".bytes")
a = ap.parse_args()

labels = {}
with open(a.labels, newline="") as f:
    for row in csv.DictReader(f):
        labels[row["Id"]] = row["Class"]

files = []
for name in sorted(os.listdir(a.data)):
    if not name.endswith(a.ext):
        continue
    sid = name[: -len(a.ext)]
    if sid not in labels:
        continue
    p = os.path.join(a.data, name)
    files.append((p, labels[sid], os.path.getsize(p)))
if not files:
    sys.exit("no matching files found - check --data, --labels and --ext")

random.Random(a.seed).shuffle(files)
os.makedirs(a.out, exist_ok=True)
for s in a.sizes:
    target = parse_size(s)
    total, chosen = 0, []
    for it in files:
        if total >= target:
            break
        chosen.append(it); total += it[2]
    path = os.path.join(a.out, "list_%s.tsv" % s.upper())
    with open(path, "w") as f:
        for p, l, sz in chosen:
            f.write("%s\t%s\t%d\n" % (p, l, sz))
    classes = len({c[1] for c in chosen})
    print("%s: %d files, %.1f MB on disk, %d classes -> %s" % (s, len(chosen), total / 1e6, classes, path))
