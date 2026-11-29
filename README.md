# Parallel Feature Extraction for Malware Detection

**Scalable opcode and byte n-gram analysis with OpenMP and MPI**

CS426 – Parallel and Distributed Computing | Fall 2026 | Final Semester Project
National Cyber Security Academy (NCSA), Department of Cyber Security, Air University, Islamabad

Submitted to: Sir Muhammad Ahmad Nawaz
> **Status:** Phase 0 (Scope & Strategy). The sequential baseline and all parallel versions are not yet implemented. No performance numbers appear in this README until they have been measured by the team on real hardware.

---

## 1. Team

| Name | Roll No. |
|---|---|
| Arifa Eman Asif | 241537 |
| Rida Omer | 241507 |
| Maryam Munir | 241589 |

**Designated lead:** Rida Omer


---

## 2. Problem Statement

Static malware detection systems feed machine learning models with numerical features extracted from executables, most commonly byte n-grams and opcode n-grams. Producing those features is the slowest stage of the pipeline: every file in a corpus must be read, disassembled, scanned, and counted. A serial extractor therefore delays model training, retraining on new samples, and large-scale scanning.

**Problem:** serial feature extraction does not scale to large malware corpora, which slows the build-and-update cycle of detection models.

**Objective:** design and build a hybrid parallel feature-extraction engine in C/C++ that uses **MPI** to distribute files across processes and **OpenMP** to parallelise work across the cores inside each process. The engine extracts opcode and byte n-gram features from a labelled malware corpus. The resulting feature matrix is used to train a classifier that assigns each sample to its malware family.

**Expected outcomes**

1. A correct sequential baseline extractor.
2. Parallel extractors (OpenMP, MPI, and hybrid MPI + OpenMP) whose output matches the baseline.
3. A labelled sparse feature matrix built from the corpus.
4. A classifier trained on that matrix, used to validate that the features are meaningful.
5. A benchmark report with speedup, efficiency, and scaling studies (strong and weak) against the sequential baseline.

**Relevance to security:** the project shows how defenders statically fingerprint malicious code. This informs how payloads, loaders, and implants are analysed, and why evasion techniques such as obfuscation target exactly these features.

---

## 3. Justification of Computational Intensity

- Every file must be read, disassembled with Capstone, scanned for n-grams (opcode n = 2 to 4, byte n = 1 to 3), and hashed into a fixed-size vector. The cost scales with the total bytes in the corpus.
- The target corpus (Microsoft Malware Classification Challenge, BIG 2015) is on the order of hundreds of gigabytes in full. We will use subsets sized to our hardware.
- File sizes vary widely, so the workload is **irregular**: naive equal-count partitioning is expected to cause load imbalance. This is a real scheduling problem, not a textbook loop.
- The pipeline contains real communication and synchronisation: distributing file lists, combining document-frequency and class-count statistics across processes, and collecting results.
- It has a multi-stage structure (index, partition, extract, aggregate, select), so the sequential fraction and communication costs are expected to be visible and analysable.

**How this will be confirmed (Phase 1):** we will measure sequential wall-clock time on at least three corpus sizes and choose the experiment sizes so the sequential run takes seconds to minutes on a single core, as the guidelines require. Measured baseline timings will be added to this README at that point.

---

## 4. Sequential Algorithm (Baseline)

The sequential baseline processes the whole corpus in a single thread:

```
Input : list of (file path, family label) pairs
Output: sparse feature matrix X (one row per file), label vector y

1. Index the corpus: collect file paths, sizes, labels
2. For each file f in the list:
     a. Read f into a buffer
     b. Obtain the instruction stream:
          - opcode path: convert the file to raw bytes and disassemble
                         with Capstone (x86) -> opcode sequence
          - byte path:   use raw bytes
     c. Count n-grams:
          - opcode n-grams, n = 2..4
          - byte n-grams,   n = 1..3
     d. Map each n-gram to an index in [0, 2^20) with a deterministic
        hash function (feature hashing); accumulate counts -> sparse vector
     e. Append the sparse vector to X
3. Compute document frequency per feature across all files
4. Apply TF-IDF weighting
5. Select the top-k features (chi-square or mutual information)
6. (Separate Python stage) Train and evaluate LightGBM and Random Forest
   with stratified 5-fold cross-validation
```

This version is the reference for **correctness** (parallel output must match it) and for **performance** (all speedups are computed against it).

---

## 5. Planned Parallelisation Strategies

We implement four variants from one shared core library, so all variants compute the same per-file function and differ only in how work is distributed.

| Variant | Paradigm | Description |
|---|---|---|
| `seq` | None | Sequential baseline |
| `omp` | OpenMP (shared memory) | One process, `parallel for` over files with dynamic scheduling |
| `mpi` | MPI (message passing) | P ranks, each processes its own file list sequentially |
| `hybrid` | MPI + OpenMP | P ranks, each running a T-thread OpenMP pool |

### Decomposition and mapping

- **Level 1 (MPI):** rank 0 indexes the corpus and assigns files to ranks. The primary strategy is **longest-processing-time-first (LPT)** by file size, so each rank receives a similar total workload. File lists are distributed with `MPI_Scatterv`.
- **Level 2 (OpenMP):** within a rank, files are processed with `parallel for` and dynamic scheduling, because file sizes vary. Each thread keeps its own counting structures to avoid locks and false sharing. Capstone handles are not shared between threads.
- **Aggregation:** per-feature document frequencies and class counts are combined across ranks with `MPI_Allreduce`, so TF-IDF weights and feature selection are computed in parallel. Reduced sparse vectors are then collected on rank 0 with `MPI_Gatherv`.

### Design alternatives we will evaluate

- Partitioning at the MPI level: static block, round-robin, LPT, and dynamic master-worker.
- OpenMP schedules: static, dynamic, guided.
- Hybrid configurations: for a fixed core count, different splits of ranks times threads.
- Gather strategies: full vectors, reduced (top-k) vectors, per-rank output shards.
- Workloads: byte n-grams only (light) versus opcode n-grams through Capstone (heavy).

The goal is to justify each design decision with measurements, not just assert it.

---

## 6. Target Hardware and Expected Scale of Experiments

### Hardware

| Item | Value |
|---|---|
| CPU | Intel Core i7, 8th generation |
| RAM | 16 GB |
| Cores / threads | Recorded with `lscpu` before Phase 1 experiments |
| Nodes | Single machine (MPI ranks run on one node) |
| GPU | Not used |
| OS | Linux |
| Compiler | GCC, same optimisation level for baseline and parallel builds (exact version and flags recorded in the report) |
| MPI | Open MPI 5.0.11 |
| OpenMP | Provided by the GCC toolchain |

Because all experiments run on one machine, MPI communication goes over shared memory, not a network. The report will state this limitation and discuss how results might differ on a multi-node cluster.

### Expected scale

- **Corpus subsets:** at least three sizes, chosen so sequential runtime spans seconds to several minutes. Exact file counts are fixed after the Phase 1 timing measurements. With 16 GB of RAM, subsets are sized to fit comfortably, and cold-cache versus in-memory behaviour is reported.
- **Strong scaling:** fixed corpus; vary threads (OpenMP), ranks (MPI), and ranks x threads (hybrid) up to the number of physical cores, with a separate set of runs using hyperthreads.
- **Weak scaling:** corpus grows with resources, with work defined as total bytes per core (not file count).
- **Repetitions:** at least five runs per configuration, reporting median and spread.

---

## 7. Evaluation Plan

**Performance**

- Speedup `S = T_seq / T_p` and efficiency `E = S / p`, where `T_seq` is the sequential baseline (not the parallel code at p = 1).
- Per-stage timing: indexing, partitioning, extraction, aggregation, selection, gather.
- Load imbalance (maximum rank time divided by mean rank time).
- I/O versus compute separation (cold-cache versus in-memory runs).
- Discussion of non-ideal behaviour: Amdahl effects, communication overhead, load imbalance, memory bandwidth.

**Correctness**

- A `verify` tool compares each parallel variant's feature output with the sequential output (exact match for integer counts; documented tolerance for TF-IDF floats), across several rank, thread, and schedule settings.
- Edge-case tests: empty files, files shorter than the n-gram length, very large files, undecodable files, more ranks than files.

**Classification quality (validation only)**

- Nine-class family classification with stratified 5-fold cross-validation, reported as accuracy, macro precision, macro recall, macro F1-score, and multi-class ROC-AUC (one-vs-rest).
- Since parallel and sequential feature matrices are identical, classification quality is unchanged by construction. The classifier shows the extracted features are meaningful.

---

## 8. Data

- **Corpus:** Microsoft Malware Classification Challenge (BIG 2015), Ronen et al., arXiv:1802.10135, nine malware families, used as provided.
- **Labels:** the family labels distributed with the dataset. We deliberately use nine-family classification and do not collect a separate benign set, which avoids mixing benign and malware samples from different sources and the dataset bias that could cause.
- **Format handling:** the dataset ships as hex-dump byte files and disassembly files. The opcode path converts the byte dump to a raw byte buffer for Capstone and documents how unknown bytes are treated. The format of our copy is checked at the start of Phase 1.
- All samples are stored **read-only** and are **analysed statically only**. Samples are never executed.

---

## 9. Repository Structure 

```
.
├── README.md
├── CMakeLists.txt
├── src/
│   ├── core/       shared per-file extraction (reader, hash, Capstone, n-grams)
│   └── seq/        sequential baseline
├── tests/          run_tests.sh, make_test_data.py
├── scripts/        make_subsets.py, bench.py, analyze.py, ref_check.py, record_env.sh
├── docs/           PHASE1_PLAN.md, PHASE1_RUNBOOK.md, test and reference-check outputs
└── results/        bench.csv, environment.txt, analysis/ (tables and plots)

Planned for later phases: src/omp/, src/mpi/, src/hybrid/, tools/verify/
```

### Branch and tag strategy

- `main`: stable, always builds; only merged from reviewed branches.
- `dev`: integration branch.
- Feature branches: `feat/<name>` (for example `feat/seq-baseline`, `feat/omp`, `feat/mpi`, `feat/hybrid`, `feat/verify`), merged into `dev` through pull requests.
- Commits are small and frequent; every member commits their own work.
- Tags mark each phase deliverable: `phase0-scope`, `phase1-sequential`, `phase2-parallel-v1`, `phase3-full-parallel`, `phase4-final`.

---

## 10. Build and Run Instructions

> These commands describe the intended interface and are finalised in Phase 1, once the sequential version exists.

**Dependencies:** a C++17 compiler (GCC), CMake, OpenMP, Open MPI, Capstone, and Python 3 with scikit-learn and LightGBM for the ML stage.

```bash
# Build everything
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j

# Sequential baseline
./build/seq --corpus <corpus_dir> --labels <labels_file> --out <out_dir>

# OpenMP (T threads)
OMP_NUM_THREADS=<T> ./build/omp --corpus <corpus_dir> --labels <labels_file> --out <out_dir>

# MPI (P ranks)
mpirun -np <P> ./build/mpi --corpus <corpus_dir> --labels <labels_file> --out <out_dir>

# Hybrid (P ranks x T threads)
OMP_NUM_THREADS=<T> mpirun -np <P> ./build/hybrid --corpus <corpus_dir> --labels <labels_file> --out <out_dir>

# Verify parallel output against the baseline
./build/verify <seq_out_dir> <parallel_out_dir>
```

---

## 11. Timeline

| Phase | Week | Deliverable | Tag |
|---|---|---|---|
| 0 | 10 | Scope pack, repository, plan | `phase0-scope` |
| 1 | 11 | Correct sequential baseline, timings on three sizes, refined plan | `phase1-sequential` |
| 2 | 12 | First parallel version, correctness evidence, preliminary speedups | `phase2-parallel-v1` |
| 3 | 13 | Second paradigm and hybrid, full experiments, draft report | `phase3-full-parallel` |
| 4 | 14 | Final report, live demo, individual viva | `phase4-final` |

---

## 12. Originality and Ethics Declaration

**Originality.** All implementations in this repository are the original work of the team. No public repository solutions are submitted as our own. External libraries (OpenMP, MPI, Capstone, scikit-learn, LightGBM) are used as libraries and are credited in the references. Every team member can explain the decomposition, communication pattern, synchronisation, and measured performance of the code they submit.

**Measurement integrity.** All performance numbers in this repository are measured by the team on real hardware. No timing data is fabricated or taken from theory. Methodology (hardware, compiler flags, number of runs, measurement method) is documented so results can be reproduced.

**Ethics and safety.**

- Malware samples are used for **static analysis only** and are **never executed**.
- Samples are stored read-only and are not redistributed.
- The project is purely educational and defensive: it extracts features for detection and contains no code to create, modify, or deploy malware.
- Use of the real malware corpus for static analysis is declared here and will be confirmed with the instructor during Phase 0.

---

## 13. References

1. J. Z. Kolter and M. A. Maloof, "Learning to detect and classify malicious executables in the wild," *JMLR*, vol. 7, pp. 2721–2744, 2006.
2. R. Ronen, M. Radu, C. Feuerstein, E. Yom-Tov, and M. Ahmadi, "Microsoft Malware Classification Challenge," arXiv:1802.10135, 2018.
3. H. S. Anderson and P. Roth, "EMBER: An open dataset for training static PE malware machine learning models," arXiv:1804.04637, 2018.
4. E. Raff et al., "Malware detection by eating a whole EXE," arXiv:1710.09435, 2017.
5. OpenMP Architecture Review Board, *OpenMP Application Programming Interface*, Version 5.2, 2021.
6. Message Passing Interface Forum, *MPI: A Message-Passing Interface Standard*, Version 4.0, 2021.
7. N. A. Quynh, "Capstone: Next generation disassembly framework," Black Hat USA, 2014.
8. G. Ke et al., "LightGBM: A highly efficient gradient boosting decision tree," *NIPS 30*, 2017, pp. 3146–3154.
9. K. Weinberger et al., "Feature hashing for large scale multitask learning," *ICML*, 2009, pp. 1113–1120.
10. F. Pedregosa et al., "Scikit-learn: Machine learning in Python," *JMLR*, vol. 12, pp. 2825–2830, 2011.
