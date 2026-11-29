# Measured inputs for the Phase 1 refined plan
(auto-generated from results/bench.csv; configuration used for the breakdown: **seq-1600MB**)

## Where the time goes (median of 5 runs, seq-1600MB)

| Stage | Seconds | % of total |
|---|---|---|
| index | 0.000 | 0.0% |
| read | 6.996 | 9.0% |
| opcode | 48.489 | 62.6% |
| byte | 7.368 | 9.5% |
| sparse | 12.003 | 15.5% |
| df | 0.388 | 0.5% |
| tfidf | 2.473 | 3.2% |
| select | 0.134 | 0.2% |
| **total** | **77.443** | 100% |

- Per-file loop (read + opcode + byte + sparse): 96.7% of runtime.
- Read/convert (I/O + hex-dump parsing): 9.0%; opcode (Capstone + hashing): 62.6%; byte n-grams: 9.5%.
- Post-loop stages (document frequency, TF-IDF, selection): 3.9%; indexing: 0.0%.
- Serial fraction if post-loop stages stay serial: f = 0.039.  If they are parallelised: f = 0.000 (indexing only).
- Peak memory: 1401 MB; throughput: 2.98 MB/s of binary data.

## Predicted Amdahl limits (MODEL, not measurements)

| p | Max speedup, post-loop serial | Max speedup, post-loop parallelised |
|---|---|---|
| 1 | 1.00 | 1.00 |
| 2 | 1.93 | 2.00 |
| 4 | 3.58 | 4.00 |
| 6 | 5.03 | 6.00 |
| 8 | 6.30 | 8.00 |
| 12 | 8.42 | 12.00 |

Asymptotic limits: 25.9x (post-loop serial); no meaningful limit (indexing is below 0.5% of runtime; real limits will come from I/O, communication and load imbalance) (post-loop parallelised).
The Amdahl model ignores communication, I/O saturation and load imbalance, so measured speedups should fall below it.

## Workload irregularity (perfile_seq-1600MB.csv, 300 files)

- Binary size: min 0.000 MB, median 0.792 MB, mean 0.770 MB, max 3.647 MB (max/median = 4.6x).
- Largest 10% of files hold 30.9% of all bytes.
- Spearman correlation between file size and per-file time: **0.942**.

## Predicted load imbalance (SIMULATION from measured per-file times; 1.00 = perfect)

Imbalance = (busiest rank's time) / (mean rank time). Not an MPI run.

| p ranks | static block | round-robin | LPT by size | dynamic (greedy on actual time) |
|---|---|---|---|---|
| 2 | 1.03 | 1.03 | 1.00 | 1.00 |
| 4 | 1.07 | 1.11 | 1.01 | 1.01 |
| 6 | 1.09 | 1.11 | 1.03 | 1.01 |
| 8 | 1.14 | 1.12 | 1.02 | 1.02 |
| 12 | 1.19 | 1.29 | 1.07 | 1.04 |
