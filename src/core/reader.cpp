#include "reader.hpp"
#include <cstdio>

static inline int hexval(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static bool ends_with(const std::string& s, const std::string& suf) {
    return s.size() >= suf.size() && s.compare(s.size() - suf.size(), suf.size(), suf) == 0;
}

bool load_bytes(const std::string& path, std::vector<uint8_t>& out) {
    out.clear();
    FILE* f = std::fopen(path.c_str(), "rb");
    if (!f) return false;
    std::fseek(f, 0, SEEK_END);
    long sz = std::ftell(f);
    std::fseek(f, 0, SEEK_SET);
    if (sz <= 0) { std::fclose(f); return true; }
    std::vector<char> raw((size_t)sz);
    size_t got = std::fread(raw.data(), 1, raw.size(), f);
    std::fclose(f);
    raw.resize(got);

    if (!ends_with(path, ".bytes")) {                 // raw binary
        out.assign(raw.begin(), raw.end());
        return true;
    }
    // hex-dump text: parse line by line
    out.reserve(raw.size() / 3);
    size_t i = 0, n = raw.size();
    while (i < n) {
        // skip the address token at the start of the line
        while (i < n && raw[i] != ' ' && raw[i] != '\n') i++;
        // parse remaining tokens until end of line
        while (i < n && raw[i] != '\n') {
            while (i < n && (raw[i] == ' ' || raw[i] == '\r')) i++;
            if (i >= n || raw[i] == '\n') break;
            size_t j = i;
            while (j < n && raw[j] != ' ' && raw[j] != '\n' && raw[j] != '\r') j++;
            if (j - i == 2) {
                int a = hexval(raw[i]), b = hexval(raw[i + 1]);
                if (a >= 0 && b >= 0) out.push_back((uint8_t)((a << 4) | b));
                // "??" fails hexval -> dropped on purpose
            }
            i = j;
        }
        if (i < n) i++;                               // consume '\n'
    }
    return true;
}
