#pragma once
#include <cstdint>
#include <string>
#include <vector>

// Loads a sample into a raw byte buffer.
//  - files ending in ".bytes" are treated as hex dumps (BIG 2015 style):
//        "00401000 56 8D 44 24 08 ?? ..."   -> first token (address) skipped,
//        two-digit hex tokens become bytes, "??" (unknown byte) tokens are DROPPED.
//  - any other file is read as raw binary.
// Returns false if the file cannot be opened. An empty file gives an empty buffer.
bool load_bytes(const std::string& path, std::vector<uint8_t>& out);
