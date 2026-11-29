# Phase 1 Runbook: exactly what to do, in order

Total hands-on time: roughly 3 to 5 hours, plus the benchmark runs (which just wait).
Run everything from the repository root. Every number you submit must come from YOUR machine.

## 0. One-time setup (Ubuntu / Debian / WSL2)

```bash
sudo apt update
sudo apt install -y build-essential cmake pkg-config libcapstone-dev python3-pip
pip install numpy matplotlib --break-system-packages
# Python Capstone must match the C library's version (used only by the reference check):
pip install "capstone==$(pkg-config --modversion capstone)" --break-system-packages
```

## 1. Build and test (about 5 minutes)

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j
bash tests/run_tests.sh          # must end with ALL TESTS PASSED
bash scripts/record_env.sh       # saves CPU / RAM / compiler info to results/environment.txt
```

## 2. Get the real data and LOOK at it (about 20 minutes)

1. Put the BIG 2015 training files in a folder, for example `~/data/train/` (files like `<Id>.bytes`)
   and keep `trainLabels.csv` (columns `Id,Class`) next to it.
2. Open two files and check the format matches what the reader expects:
   ```bash
   head -3 ~/data/train/$(ls ~/data/train | head -1)
   ```
   Each line should look like `00401000 56 8D 44 24 08 ...` (address, then hex bytes, `??` for unknown).
   If your copy differs (raw binaries, different layout), tell your teammates and adjust `src/core/reader.cpp`
   before continuing. Write what you found in the report.

## 3. Pick three or more sizes BY RUNTIME (about 30 minutes)

Make a few trial subsets and time them once each to see how long they take:

```bash
python3 scripts/make_subsets.py --data ~/data/train --labels ~/data/trainLabels.csv \
        --sizes 50MB 200MB 800MB --out results/lists
for s in 50MB 200MB 800MB; do
  build/seq --list results/lists/list_$s.tsv --out /tmp/trial | tr ' ' '\n' | grep t_total
done
```

Target: one size about 10 to 30 s, one about 1 to 2 min, one about 5+ min. Adjust the sizes and
rerun `make_subsets.py` until that is true. Keep seed 426 (default) so the lists never change.
Do not go beyond what fits comfortably in your 16 GB RAM (the program prints peak memory).

## 4. Benchmark (leave it running)

Close other apps, plug in the laptop, set the power profile to performance. Run in a mixed order
so thermal throttling does not bias one size (do NOT run all small ones first).

```bash
python3 scripts/bench.py --exe build/seq --list results/lists/list_200MB.tsv --label seq-200MB --runs 5
python3 scripts/bench.py --exe build/seq --list results/lists/list_800MB.tsv --label seq-800MB --runs 5
python3 scripts/bench.py --exe build/seq --list results/lists/list_50MB.tsv  --label seq-50MB  --runs 5
```

Optional but valuable (needs passwordless sudo): one cold-cache run per size, e.g.
`... --label seq-200MB-cold --runs 3 --drop-caches`.
Optional workload comparison: add `--mode byte` and `--mode opcode` runs with labels like `seq-200MB-byteonly`.
Watch for the "checksum differs" warning: it must never appear.

## 5. Check correctness against the Python reference (about 10 minutes)

```bash
head -40 results/lists/list_50MB.tsv > /tmp/small.tsv
build/seq --list /tmp/small.tsv --out /tmp/ref --mode byte   --dump-raw
python3 scripts/ref_check.py --list /tmp/small.tsv --raw /tmp/ref/raw_counts.bin --mode byte
build/seq --list /tmp/small.tsv --out /tmp/ref2 --mode opcode --dump-raw
python3 scripts/ref_check.py --list /tmp/small.tsv --raw /tmp/ref2/raw_counts.bin --mode opcode \
        --cs-c-major $(pkg-config --modversion capstone | cut -d. -f1)
```

Both must print "files match" with no MISMATCH lines. Paste the output into the report.

## 6. Analyse (1 minute)

```bash
python3 scripts/analyze.py --bench results/bench.csv --dir results
```

This writes `results/analysis/summary.md` (baseline table), `plan_inputs.md` (numbers for the plan)
and three PNG plots.

## 7. Fill in the report and plan (about 1 to 2 hours)

1. Open `docs/PHASE1_PLAN.md`. Every `<<FILL ...>>` marker needs a number or choice from
   `results/analysis/plan_inputs.md`. Delete the guidance text in italics when done.
2. Paste the table from `results/analysis/summary.md` into the README section "Phase 1 results".
3. In the README, replace `<<FILL>>` markers (hardware details from `results/environment.txt`,
   Open MPI version once installed).
4. Read the plan out loud together. Everyone must be able to explain every decision.

## 8. Commit and tag (progressive history matters)

Each member commits their own work with meaningful messages. Do NOT squash everything into one commit.

```bash
git checkout -b feat/seq-baseline          # or use your branch strategy
git add . && git commit -m "Phase 1: <what you did>"
git checkout dev && git merge feat/seq-baseline
git tag phase1-sequential && git push --tags
```

## 9. Submit

Repository link + `README.md` build/run section + `results/analysis/summary.md` + `docs/PHASE1_PLAN.md`
(export the plan and baseline table to PDF if the instructor wants a document).

## If something goes wrong

| Symptom | Fix |
|---|---|
| `cmake` cannot find capstone | `sudo apt install libcapstone-dev pkg-config` |
| opcode reference says SKIPPED | `pip install "capstone==$(pkg-config --modversion capstone)" --break-system-packages` |
| "checksum differs between runs" | stop and debug: output must be deterministic (check for uninitialised memory or a changed list file) |
| runs vary by more than ~10% | plug in power, close apps, let the laptop cool, rerun; report the spread honestly |
| out of memory | use smaller subsets; the program keeps all per-file vectors in memory |
