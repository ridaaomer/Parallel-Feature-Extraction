# Baseline timing summary (sequential)

| Config | Files | Disk MB | Binary MB | Runs | Median T (s) | Min (s) | Max (s) | Throughput (MB/s of binary) | Peak RSS (MB) |
|---|---|---|---|---|---|---|---|---|---|
| seq-250MB | 59 | 267.7 | 46.3 | 5 | 13.824 | 13.488 | 14.375 | 3.35 | 310 |
| seq-800MB | 181 | 840.0 | 143.2 | 5 | 44.666 | 43.692 | 52.366 | 3.21 | 862 |
| seq-1600MB | 300 | 1384.6 | 231.1 | 5 | 77.443 | 76.054 | 85.888 | 2.98 | 1401 |

Timed region: list parsing through feature selection (output writing excluded). Warm-up runs discarded unless noted. Cold-cache configs: none.
