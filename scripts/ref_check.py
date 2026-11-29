#!/usr/bin/env python3
"""Independent Python reference for the extractor (correctness evidence).

Re-implements the hex-dump reader, the hashing and the n-gram counting from scratch in Python
(no shared code with the C++), then compares against `seq --dump-raw`.

  build/seq --list L.tsv --out /tmp/o --mode byte --dump-raw
  python3 scripts/ref_check.py --list L.tsv --raw /tmp/o/raw_counts.bin --mode byte

Byte mode: exact comparison of every (bucket, count) pair.
Opcode mode: exact comparison; needs the Python and C Capstone major versions to match.
If they differ the check is SKIPPED (exit code 3): instruction ids and some decodings differ
between Capstone versions. Install the matching Python version:
    pip install "capstone==$(pkg-config --modversion capstone)"
"""
import argparse, struct, sys

M64 = (1 << 64) - 1
FNV_OFFSET, FNV_PRIME = 1469598103934665603, 1099511628211
DIM = 1 << 20

def fnv_start(tag):
    return ((FNV_OFFSET ^ tag) * FNV_PRIME) & M64
def fnv_byte(h, b):
    return ((h ^ b) * FNV_PRIME) & M64
def fnv_u32(h, v):
    for i in range(4):
        h = fnv_byte(h, (v >> (8 * i)) & 0xFF)
    return h
def bucket(h):
    h ^= h >> 33; h = (h * 0xff51afd7ed558ccd) & M64
    h ^= h >> 33; h = (h * 0xc4ceb9fe1a85ec53) & M64
    h ^= h >> 33
    return h & (DIM - 1)

def load_bytes(path):
    data = open(path, "rb").read()
    if not path.endswith(".bytes"):
        return bytes(data)
    out = bytearray()
    for line in data.split(b"\n"):
        toks = line.split()
        for t in toks[1:]:                      # first token is the address
            if len(t) == 2:
                try:
                    out.append(int(t, 16))
                except ValueError:              # '??' dropped
                    pass
    return bytes(out)

def byte_counts(buf, counts):
    for i in range(len(buf)):
        for n in (1, 2, 3):
            if i + 1 < n:
                continue
            h = fnv_start((0 << 4) | n)
            for k in range(i + 1 - n, i + 1):
                h = fnv_byte(h, buf[k])
            b = bucket(h); counts[b] = counts.get(b, 0) + 1

def opcode_counts(buf, counts):
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    win, n_insn, off, total = [], 0, 0, 0
    while off < len(buf):
        last_end = off
        for insn in md.disasm(buf[off:], off):
            n_insn += 1
            win.append(insn.id); win = win[-4:]
            for n in range(2, len(win) + 1):
                h = fnv_start((1 << 4) | n)
                for v in win[-n:]:
                    h = fnv_u32(h, v)
                b = bucket(h); counts[b] = counts.get(b, 0) + 1; total += 1
            last_end = insn.address + insn.size
        if last_end >= len(buf):
            break
        win = []                                # undecodable byte: skip 1, reset window
        off = last_end + 1
    return n_insn, total

def read_raw(path):
    rows = []
    with open(path, "rb") as f:
        while True:
            hdr = f.read(8)
            if len(hdr) < 8:
                break
            idx, nnz = struct.unpack("<II", hdr)
            data = struct.unpack("<%dI" % (2 * nnz), f.read(8 * nnz)) if nnz else ()
            rows.append({data[2 * j]: data[2 * j + 1] for j in range(nnz)})
    return rows

ap = argparse.ArgumentParser()
ap.add_argument("--list", required=True)
ap.add_argument("--raw", required=True)
ap.add_argument("--mode", choices=["byte", "opcode"], required=True)
ap.add_argument("--cs-c-major", type=int, default=None, help="C Capstone major version (from STATS capstone=)")
a = ap.parse_args()

paths = [l.split("\t")[0] for l in open(a.list).read().splitlines() if l and not l.startswith("#")]
raw = read_raw(a.raw)
if len(raw) != len(paths):
    sys.exit("FAIL: %d rows in raw dump but %d files in list" % (len(raw), len(paths)))

exact = True
if a.mode == "opcode":
    import capstone
    pymaj = capstone.cs_version()[0]
    if a.cs_c_major is not None and a.cs_c_major != pymaj:
        print("SKIPPED: Python Capstone major %d != C Capstone major %d. Instruction ids (and some "
              "decodings) differ between versions, so a comparison would be meaningless.\n"
              "Fix: pip install \"capstone==$(pkg-config --modversion capstone)\"" % (pymaj, a.cs_c_major))
        sys.exit(3)

bad = 0
for p, got in zip(paths, raw):
    buf = load_bytes(p)
    counts = {}
    if a.mode == "byte":
        byte_counts(buf, counts)
    else:
        opcode_counts(buf, counts)
    if exact:
        ok = counts == got
    else:
        ok = sum(counts.values()) == sum(got.values())
    if not ok:
        bad += 1
        print("MISMATCH:", p, "python distinct=%d total=%d | c++ distinct=%d total=%d" % (
            len(counts), sum(counts.values()), len(got), sum(got.values())))
print("%s check (%s): %d/%d files match%s" % (a.mode, "exact" if exact else "totals only",
      len(paths) - bad, len(paths), "" if not bad else "  <-- FAIL"))
sys.exit(1 if bad else 0)
