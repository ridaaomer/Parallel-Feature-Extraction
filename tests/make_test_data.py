#!/usr/bin/env python3
"""Create small hand-checkable test files and a tiny synthetic corpus.

tests/data/empty.bin      0 bytes                       -> no features
tests/data/short1.bin     1 byte                        -> only a 1-gram
tests/data/aaab.bin       "AAAB"                        -> worked by hand in tests/run_tests.sh
tests/data/dump.bytes     hex dump with '??' tokens     -> '??' must be dropped
tests/data/synth_*.bytes  random x86-ish hex dumps      -> determinism / reference-check corpus
These are SYNTHETIC test inputs, not malware.
"""
import os, random

d = os.path.join(os.path.dirname(__file__), "data")
os.makedirs(d, exist_ok=True)
open(os.path.join(d, "empty.bin"), "wb").close()
open(os.path.join(d, "short1.bin"), "wb").write(b"A")
open(os.path.join(d, "aaab.bin"), "wb").write(b"AAAB")

# dump.bytes: 4 + 3 known bytes with one '??' in the middle -> buffer is 90 90 90 90 C3 90 (6 bytes... see below)
with open(os.path.join(d, "dump.bytes"), "w") as f:
    f.write("00401000 90 90 ?? 90 90 C3 90 90 90 90 90 90 90 90 90 90\n")
    f.write("00401010 ?? ?? ??\n")
# expected buffer: 90 90 90 90 C3 90 x10  -> 4 + 1 + 10 = 15 bytes ('??' dropped: 4 of them)

rng = random.Random(7)
# a mix of common x86 opcodes so Capstone decodes real instruction runs, plus random noise
common = [0x55, 0x8B, 0xEC, 0x83, 0xE4, 0xF0, 0x50, 0x51, 0x6A, 0x00, 0xE8, 0x01, 0x02, 0x03, 0x04,
          0x89, 0x45, 0xFC, 0xC9, 0xC3, 0x33, 0xC0, 0x5D, 0x90, 0xFF, 0x15, 0x74, 0x10]
classes = [1, 2, 3]
lines = []
for i in range(30):
    n = rng.randint(2000, 40000)                       # irregular sizes on purpose
    data = bytes((rng.choice(common) if rng.random() < 0.8 else rng.randrange(256)) for _ in range(n))
    p = os.path.join(d, "synth_%02d.bytes" % i)
    with open(p, "w") as f:
        for off in range(0, n, 16):
            chunk = data[off:off + 16]
            f.write("%08X %s\n" % (0x401000 + off, " ".join("%02X" % b for b in chunk)))
    lines.append("%s\t%d\t%d" % (os.path.abspath(p), classes[i % 3], os.path.getsize(p)))
open(os.path.join(d, "synth_list.tsv"), "w").write("\n".join(lines) + "\n")
print("test data written to", d)
