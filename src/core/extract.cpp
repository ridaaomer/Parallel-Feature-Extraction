#include "extract.hpp"
#include "reader.hpp"
#include <algorithm>
#include <chrono>
#include <stdexcept>

using Clock = std::chrono::steady_clock;
static inline double secs(Clock::time_point a, Clock::time_point b) {
    return std::chrono::duration<double>(b - a).count();
}

Extractor::Extractor(bool do_bytes, bool do_opcodes)
    : do_bytes_(do_bytes), do_opcodes_(do_opcodes), count_(FEATURE_DIM, 0) {
    touched_.reserve(1 << 16);
    if (do_opcodes_) {
        // BIG 2015 samples are 32-bit x86 PE files.
        if (cs_open(CS_ARCH_X86, CS_MODE_32, &handle_) != CS_ERR_OK)
            throw std::runtime_error("cs_open failed");
        insn_ = cs_malloc(handle_);     // reusable instruction object -> no per-insn allocation
    }
}

Extractor::~Extractor() {
    if (insn_) cs_free(insn_, 1);
    if (do_opcodes_) cs_close(&handle_);
}

// byte n-grams, n = 1..3
void Extractor::byte_ngrams() {
    const size_t L = buf_.size();
    for (size_t i = 0; i < L; i++) {
        for (int n = 1; n <= 3; n++) {
            if (i + 1 < (size_t)n) continue;
            uint64_t h = fnv_start((uint8_t)((0 << 4) | n));
            for (size_t k = i + 1 - n; k <= i; k++) h = fnv_byte(h, buf_[k]);
            bump(bucket(h));
        }
    }
}

// opcode n-grams, n = 2..4, over Capstone instruction ids.
// Linear sweep: on an undecodable byte we skip exactly one byte and reset the n-gram window
// so no n-gram spans the junk.
uint64_t Extractor::opcode_ngrams() {
    const uint8_t* code = buf_.data();
    size_t size = buf_.size();
    uint64_t addr = 0;
    uint32_t win[4];
    int wlen = 0;
    uint64_t n_insn = 0;
    while (size > 0) {
        if (cs_disasm_iter(handle_, &code, &size, &addr, insn_)) {
            n_insn++;
            if (wlen < 4) win[wlen++] = insn_->id;
            else { win[0] = win[1]; win[1] = win[2]; win[2] = win[3]; win[3] = insn_->id; }
            for (int n = 2; n <= wlen; n++) {
                uint64_t h = fnv_start((uint8_t)((1 << 4) | n));
                for (int k = wlen - n; k < wlen; k++) h = fnv_u32(h, win[k]);
                bump(bucket(h));
            }
        } else {
            code++; size--; addr++;     // skip one undecodable byte
            wlen = 0;
        }
    }
    return n_insn;
}

void Extractor::run(const std::string& path, FileResult& out) {
    out = FileResult();
    auto t0 = Clock::now();
    out.ok = load_bytes(path, buf_);
    auto t1 = Clock::now();
    out.t_read = secs(t0, t1);
    out.bin_bytes = buf_.size();
    if (!out.ok) return;

    if (do_opcodes_) {
        auto a = Clock::now();
        out.n_insn = opcode_ngrams();
        out.t_opcode = secs(a, Clock::now());
    }
    if (do_bytes_) {
        auto a = Clock::now();
        byte_ngrams();
        out.t_byte = secs(a, Clock::now());
    }
    // turn the dense counters into a sorted sparse vector and reset only what was touched
    auto a = Clock::now();
    std::sort(touched_.begin(), touched_.end());
    out.vec.reserve(touched_.size());
    for (uint32_t b : touched_) { out.vec.emplace_back(b, count_[b]); count_[b] = 0; }
    touched_.clear();
    out.t_sparse = secs(a, Clock::now());
}
