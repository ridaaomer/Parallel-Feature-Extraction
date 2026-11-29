# Phase 1: Refined Decomposition and Mapping Plan

All numbers below were measured by the team (see `results/bench.csv`, `results/analysis/`). Predicted values are
labelled as model or simulation results.

## 1. Baseline measurements

Environment: Intel Core i7-8665U (4 cores / 8 threads), 16 GB RAM (WSL2 limited to 12 GB), Ubuntu under WSL2, GCC
`-O3 -march=native`, Capstone C library 5.0. Protocol: 1 warm-up run discarded, 5 recorded runs, warm file cache,
median with min and max. Timed region: list parsing through feature selection (output writing excluded).

| Config | Files | Disk MB | Binary MB | Median T (s) | Min (s) | Max (s) | MB/s (binary) | Peak RSS (MB) |
|---|---|---|---|---|---|---|---|---|
| seq-250MB | 59 | 267.7 | 46.3 | 13.824 | 13.488 | 14.375 | 3.35 | 310 |
| seq-800MB | 181 | 840.0 | 143.2 | 44.666 | 43.692 | 52.366 | 3.21 | 862 |
| seq-1600MB* | 300 | 1384.6 | 231.1 | 77.443 | 76.054 | 85.888 | 2.98 | 1401 |

\* Labelled 1600MB, but only 300 samples (1,385 MB on disk) were extracted, so this list holds all of them.
Checksums of the exact counts were identical across all 5 runs of each size.

Variation: max/min over 5 runs is 1.07x, 1.20x and 1.13x. An earlier single trial of the 181-file list took 30.5 s versus
the 44.7 s benchmark median (about 1.5x), so absolute times depend on machine state. Every speedup in later phases will use
a sequential baseline measured in the same session as the parallel runs.

## 2. What the baseline tells us

Stage breakdown, seq-1600MB (median of 5 runs):

| Stage | Seconds | % of total |
|---|---|---|
| index | 0.000 | 0.0% |
| read + hex-dump conversion | 6.996 | 9.0% |
| opcode (Capstone + hashing) | 48.489 | 62.6% |
| byte n-grams | 7.368 | 9.5% |
| sparse vector construction | 12.003 | 15.5% |
| document frequency | 0.388 | 0.5% |
| TF-IDF | 2.473 | 3.2% |
| chi-square selection | 0.134 | 0.2% |
| **total** | **77.443** | 100% |

- The per-file extraction loop is **96.7%** of runtime, so it is the part to parallelise first.
- Opcode extraction is **62.6%** and byte n-grams **9.5%**. Reading and converting hex dumps is **9.0%**, so the workload is
  compute-bound. These runs used a warm cache; the cold-cache I/O share is not yet measured.
- The post-loop stages (document frequency, TF-IDF, selection) are **3.9%**.
- Peak memory was **1,401 MB** at the largest size (about 1 MB per MB of hex-dump data).
- File sizes are irregular: max/median = **4.6x** (median 0.79 MB, max 3.65 MB); the largest 10% of files hold **30.9%** of
  all bytes.
- Spearman correlation between file size and per-file time = **0.942**.

## 3. Decisions for each parallel version

### 3.1 OpenMP-only (`omp`)
- Parallel `for` over files with **dynamic** scheduling, because per-file cost varies by up to about 4.6x.
  Schedules compared: `static`, `dynamic,1`, `guided`.
- One `Extractor` per thread (own Capstone handle, 4 MB dense counter, touched list, buffer). Results are written to a
  slot indexed by file number, so output is independent of scheduling and comparable byte for byte with the baseline.
- Document frequency and class counts: per-thread arrays summed at the end. With up to 9 classes this is about 40 MB per
  thread (roughly 320 MB at 8 threads), small next to the 1.4 GB baseline peak.
- TF-IDF is parallel over rows. Chi-square selection stays serial (0.2% of runtime).

### 3.2 MPI-only (`mpi`)
- Rank 0 indexes the corpus and assigns files to ranks; **primary strategy: LPT by file size**.
- Predicted imbalance (SIMULATION from measured per-file times, not an MPI run; 1.00 = perfect):

| p | static block | round-robin | LPT by size | dynamic (greedy) |
|---|---|---|---|---|
| 2 | 1.03 | 1.03 | 1.00 | 1.00 |
| 4 | 1.07 | 1.11 | 1.01 | 1.01 |
| 6 | 1.09 | 1.11 | 1.03 | 1.01 |
| 8 | 1.14 | 1.12 | 1.02 | 1.02 |
| 12 | 1.19 | 1.29 | 1.07 | 1.04 |

- **Decision:** LPT by size is primary because it is within 0.02 of the dynamic strategy up to 8 ranks and needs no extra
  messages. A dynamic master-worker version is built as the comparison. The machine has 8 logical CPUs, so the 12-rank row is
  a model result only. The simulation uses single-process timings and ignores memory-bandwidth contention.
- Distribution with `MPI_Scatterv`; each rank reads its own files and runs the same per-file function sequentially.

### 3.3 Aggregation (shared by `mpi` and `hybrid`)
- Each rank builds local document-frequency and class counts and combines them with `MPI_Allreduce(MPI_SUM)`. IDF and TF-IDF
  are computed locally; non-selected columns are dropped before sending.
- Selection stays serial on rank 0. Only reduced sparse vectors are gathered (`MPI_Gatherv`, chunked if a message could
  exceed 2 GB). Gather time and volume are measured against sending full vectors.

### 3.4 Hybrid (`hybrid`)
- P ranks x T threads with `MPI_THREAD_FUNNELED`; each rank uses the design of 3.1.
- CPU: 4 physical cores, 8 logical threads. Splits tested at C = 8: 8x1, 4x2, 2x4, 1x8; at C = 4: 4x1, 2x2, 1x4, with
  pinning flags recorded in the report.

## 4. Predicted limits (model, not measurements)

| Workers p | All post-loop stages serial (f = 0.039) | TF-IDF and df parallel, selection serial (f = 0.0017) |
|---|---|---|
| 1 | 1.00 | 1.00 |
| 2 | 1.93 | 2.00 |
| 4 | 3.58 | 3.98 |
| 8 | 6.30 | 7.90 |

The Amdahl model ignores communication, I/O saturation and load imbalance, and only 4 of the 8 logical threads are physical
cores, so measured speedups at 5 to 8 workers are expected to fall clearly below these values. Runs with 1 to 4 workers will be
reported separately from runs that use hyperthreads. All runs use one machine, so MPI traffic uses shared memory.

## 5. Experiment matrix for Phases 2 and 3

| ID | Experiment | Variable |
|---|---|---|
| A | OpenMP strong scaling | threads 1, 2, 4, 8 |
| B | MPI strong scaling | ranks 1, 2, 4, 8 |
| C | Hybrid split at fixed cores | P x T at C = 4 and C = 8 |
| D | Partitioning strategies | block, round-robin, LPT, dynamic |
| E | OpenMP schedule | static, dynamic, guided |
| F | Cold vs warm file cache | I/O mode |
| G | Weak scaling | fixed binary bytes per worker (about 29 MB per worker uses all 231 MB at 8 workers) |
| H | Stage breakdown and gather cost | per-stage time |

Method: at least 5 runs per configuration, median with min and max, barrier before the clock, same flags for baseline and
parallel builds, speedup `S = T_seq / T_p` and efficiency `E = S / p` with `T_seq` measured in the same session.

## 6. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Thermal throttling of a 15 W laptop CPU (observed spread up to 1.2x) | plug in, cooldown between runs, interleave configurations, re-measure baseline each session, report spread |
| Hyperthreads give less than a full core each | report 1 to 4 workers separately from 5 to 8 |
| Only 300 samples extracted | extract more if weak scaling needs it |
| Single node hides network cost | state the limitation; discuss multi-node behaviour |
| Size is an imperfect cost proxy | measured correlation 0.94; dynamic variant as a check |

## 7. Changes since the Scope Pack

- Parallelisation of TF-IDF and document frequency is now justified by measurement; chi-square selection stays serial (0.2%).
- Experiment sizes were fixed by runtime: 46, 143 and 231 MB of binary data (13.8 s to 77.4 s).
- Experiment scale is bounded by the actual CPU (4 cores / 8 threads); the 12-way model rows are not run on hardware.
