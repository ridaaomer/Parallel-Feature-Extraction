#!/usr/bin/env bash
# Correctness tests for the sequential baseline. Run from the repo root after building:
#   bash tests/run_tests.sh
set -u
EXE=${EXE:-build/seq}
T=tests/data
OUT=$(mktemp -d)
fail=0
ok()  { echo "PASS: $1"; }
bad() { echo "FAIL: $1"; fail=1; }

python3 tests/make_test_data.py >/dev/null

stat_of() { grep '^STATS' | tr ' ' '\n' | grep "^$1=" | cut -d= -f2; }
run()     { printf '%s\t1\n' "$@" > "$OUT/l.tsv"; $EXE --list "$OUT/l.tsv" --out "$OUT/o" --mode byte --dump-raw; }

# 1. empty file -> 0 non-zeros
nnz=$(run "$PWD/$T/empty.bin" | stat_of nnz); [ "$nnz" = "0" ] && ok "empty file gives no features" || bad "empty file nnz=$nnz"

# 2. one byte -> exactly one 1-gram
nnz=$(run "$PWD/$T/short1.bin" | stat_of nnz); [ "$nnz" = "1" ] && ok "1-byte file gives exactly one feature" || bad "1-byte nnz=$nnz"

# 3. "AAAB" worked by hand (no collisions expected in 2^20 buckets):
#    1-grams: A x3, B x1 (2 distinct, total 4); 2-grams: AA x2, AB x1 (2, total 3);
#    3-grams: AAA, AAB (2, total 2)  =>  6 distinct features, total count 9.
nnz=$(run "$PWD/$T/aaab.bin" | stat_of nnz)
sum=$(python3 - <<PY
import struct
d=open("$OUT/o/raw_counts.bin","rb").read()
idx,nnz=struct.unpack("<II",d[:8]); v=struct.unpack("<%dI"%(2*nnz),d[8:8+8*nnz])
print(sum(v[1::2]))
PY
)
[ "$nnz" = "6" ] && [ "$sum" = "9" ] && ok "AAAB: 6 distinct features, total count 9 (matches hand calculation)" || bad "AAAB nnz=$nnz sum=$sum (expected 6 and 9)"

# 4. hex dump with '??' tokens -> 15 bytes after conversion
bb=$(run "$PWD/$T/dump.bytes" | stat_of bin_bytes); [ "$bb" = "15" ] && ok "'??' tokens dropped (15 bytes)" || bad "dump.bytes bin_bytes=$bb (expected 15)"

# 5. determinism: two runs give the same checksum
c1=$($EXE --list $T/synth_list.tsv --out "$OUT/a" | stat_of checksum)
c2=$($EXE --list $T/synth_list.tsv --out "$OUT/b" | stat_of checksum)
[ -n "$c1" ] && [ "$c1" = "$c2" ] && ok "two runs give identical checksum ($c1)" || bad "checksums differ: $c1 vs $c2"
cmp -s "$OUT/a/features.svm" "$OUT/b/features.svm" && ok "feature matrix files are byte-identical" || bad "features.svm differs between runs"

# 6. independent Python reference, byte n-grams (exact)
$EXE --list $T/synth_list.tsv --out "$OUT/r" --mode byte --dump-raw >/dev/null
python3 scripts/ref_check.py --list $T/synth_list.tsv --raw "$OUT/r/raw_counts.bin" --mode byte && ok "Python reference matches C++ (byte n-grams)" || bad "byte reference mismatch"

# 7. independent Python reference, opcode n-grams (exact if Capstone majors match)
maj=$($EXE --list $T/synth_list.tsv --out "$OUT/s" --mode opcode --dump-raw | stat_of capstone | cut -d. -f1)
python3 scripts/ref_check.py --list $T/synth_list.tsv --raw "$OUT/s/raw_counts.bin" --mode opcode --cs-c-major "$maj"
rc=$?
if [ $rc = 0 ]; then ok "Python reference matches C++ (opcode n-grams)"
elif [ $rc = 3 ]; then echo "SKIP: opcode reference (Capstone version mismatch, see message above)"
else bad "opcode reference mismatch"; fi

rm -rf "$OUT"
[ $fail = 0 ] && echo "ALL TESTS PASSED" || { echo "SOME TESTS FAILED"; exit 1; }
