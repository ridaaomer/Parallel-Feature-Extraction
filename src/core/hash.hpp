// Deterministic feature hashing shared by every variant (seq, omp, mpi, hybrid).
// std::hash is NOT used: its values are not guaranteed to be stable across builds.
#pragma once
#include <cstdint>

constexpr uint32_t FEATURE_BITS = 20;
constexpr uint32_t FEATURE_DIM  = 1u << FEATURE_BITS;   // 2^20 buckets

constexpr uint64_t FNV_OFFSET = 1469598103934665603ULL;
constexpr uint64_t FNV_PRIME  = 1099511628211ULL;

// tag = (kind << 4) | n, with kind 0 = byte n-gram, 1 = opcode n-gram.
// Mixing the tag in first keeps different n-gram kinds/lengths from colliding systematically.
inline uint64_t fnv_start(uint8_t tag) {
    uint64_t h = FNV_OFFSET;
    h ^= tag;
    h *= FNV_PRIME;
    return h;
}
inline uint64_t fnv_byte(uint64_t h, uint8_t b) {
    h ^= b;
    h *= FNV_PRIME;
    return h;
}
inline uint64_t fnv_u32(uint64_t h, uint32_t v) {          // little-endian bytes
    for (int i = 0; i < 4; i++) h = fnv_byte(h, (uint8_t)((v >> (8 * i)) & 0xFF));
    return h;
}
// murmur3 fmix64 finaliser: FNV's low bits are weak, so mix before taking the bucket.
inline uint32_t bucket(uint64_t h) {
    h ^= h >> 33;
    h *= 0xff51afd7ed558ccdULL;
    h ^= h >> 33;
    h *= 0xc4ceb9fe1a85ec53ULL;
    h ^= h >> 33;
    return (uint32_t)(h & (FEATURE_DIM - 1));
}
