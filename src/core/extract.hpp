#pragma once
#include <capstone/capstone.h>
#include <cstdint>
#include <string>
#include <utility>
#include <vector>
#include "hash.hpp"

struct FileResult {
    std::vector<std::pair<uint32_t, uint32_t>> vec;   // sorted (bucket, count) pairs, integers only
    uint64_t bin_bytes = 0;                           // bytes after hex-dump conversion
    uint64_t n_insn = 0;                              // instructions decoded by Capstone
    double t_read = 0, t_opcode = 0, t_byte = 0, t_sparse = 0;   // seconds
    bool ok = true;
};

// One Extractor owns all mutable per-file state (Capstone handle, dense counter, buffers),
// so the parallel versions can simply create one Extractor per thread.
class Extractor {
public:
    Extractor(bool do_bytes, bool do_opcodes);
    ~Extractor();
    Extractor(const Extractor&) = delete;
    Extractor& operator=(const Extractor&) = delete;
    void run(const std::string& path, FileResult& out);   // the shared per-file function

private:
    bool do_bytes_, do_opcodes_;
    csh handle_{};
    cs_insn* insn_ = nullptr;
    std::vector<uint8_t> buf_;
    std::vector<uint32_t> count_;      // dense counters, FEATURE_DIM entries
    std::vector<uint32_t> touched_;    // buckets with non-zero count (so reset is cheap)
    inline void bump(uint32_t b) { if (count_[b]++ == 0) touched_.push_back(b); }
    void byte_ngrams();
    uint64_t opcode_ngrams();
};
