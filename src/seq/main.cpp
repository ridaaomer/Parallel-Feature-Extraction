// Sequential baseline: the reference for correctness and for every speedup number.
//
// Timed region (T_total) = parse file list -> per-file extraction loop -> document
// frequencies -> TF-IDF -> chi-square feature selection. Writing outputs is NOT inside
// T_total (it is reported separately as t_write). The parallel versions use the same definition.
#include <sys/resource.h>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <sstream>
#include <string>
#include <vector>
#include "extract.hpp"

using Clock = std::chrono::steady_clock;
static double secs(Clock::time_point a, Clock::time_point b) {
    return std::chrono::duration<double>(b - a).count();
}

struct Item { std::string path; int label; uint64_t disk_bytes; };

static void usage() {
    std::fprintf(stderr,
        "usage: seq --list FILE --out DIR [--mode both|byte|opcode] [--k N] [--dump-raw]\n"
        "  FILE lines: <path>\\t<label>[\\t<size_bytes>]\n");
}

int main(int argc, char** argv) {
    std::string list_path, out_dir = "out", mode = "both";
    size_t k_select = 20000;
    bool dump_raw = false;
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        if (a == "--list" && i + 1 < argc) list_path = argv[++i];
        else if (a == "--out" && i + 1 < argc) out_dir = argv[++i];
        else if (a == "--mode" && i + 1 < argc) mode = argv[++i];
        else if (a == "--k" && i + 1 < argc) k_select = std::strtoull(argv[++i], nullptr, 10);
        else if (a == "--dump-raw") dump_raw = true;
        else { usage(); return 2; }
    }
    if (list_path.empty() || (mode != "both" && mode != "byte" && mode != "opcode")) { usage(); return 2; }
    const bool do_bytes = (mode == "both" || mode == "byte");
    const bool do_opcodes = (mode == "both" || mode == "opcode");

    auto T0 = Clock::now();

    // ---- stage 1: index ----------------------------------------------------------------
    std::vector<Item> items;
    {
        std::ifstream in(list_path);
        if (!in) { std::fprintf(stderr, "cannot open list %s\n", list_path.c_str()); return 1; }
        std::string line;
        while (std::getline(in, line)) {
            if (line.empty() || line[0] == '#') continue;
            std::istringstream ss(line);
            std::string p, l, s;
            std::getline(ss, p, '\t'); std::getline(ss, l, '\t'); std::getline(ss, s, '\t');
            Item it;
            it.path = p;
            it.label = std::atoi(l.c_str());
            std::error_code ec;
            it.disk_bytes = s.empty() ? (uint64_t)std::filesystem::file_size(p, ec)
                                      : std::strtoull(s.c_str(), nullptr, 10);
            items.push_back(it);
        }
    }
    const size_t N = items.size();
    auto T1 = Clock::now();

    // ---- stage 2: per-file extraction loop ---------------------------------------------
    Extractor ex(do_bytes, do_opcodes);
    std::vector<FileResult> res(N);
    double s_read = 0, s_opc = 0, s_byte = 0, s_sparse = 0;
    uint64_t bin_bytes = 0, n_insn = 0, nnz_total = 0;
    size_t failed = 0;
    for (size_t i = 0; i < N; i++) {
        ex.run(items[i].path, res[i]);
        if (!res[i].ok) { failed++; std::fprintf(stderr, "warning: cannot read %s\n", items[i].path.c_str()); }
        s_read += res[i].t_read; s_opc += res[i].t_opcode;
        s_byte += res[i].t_byte; s_sparse += res[i].t_sparse;
        bin_bytes += res[i].bin_bytes; n_insn += res[i].n_insn; nnz_total += res[i].vec.size();
    }
    auto T2 = Clock::now();

    // ---- stage 3: document frequencies (overall and per class) -------------------------
    std::vector<int> classes;
    for (auto& it : items) classes.push_back(it.label);
    std::sort(classes.begin(), classes.end());
    classes.erase(std::unique(classes.begin(), classes.end()), classes.end());
    const size_t C = classes.size();
    std::map<int, size_t> cidx;
    for (size_t c = 0; c < C; c++) cidx[classes[c]] = c;

    std::vector<uint32_t> df(FEATURE_DIM, 0), cdf(C * (size_t)FEATURE_DIM, 0), class_n(C, 0);
    for (size_t i = 0; i < N; i++) {
        size_t c = cidx[items[i].label];
        class_n[c]++;
        for (auto& pr : res[i].vec) { df[pr.first]++; cdf[c * FEATURE_DIM + pr.first]++; }
    }
    auto T3 = Clock::now();

    // ---- stage 4: TF-IDF (sublinear tf, smoothed idf, L2-normalised rows) ---------------
    std::vector<double> idf(FEATURE_DIM);
    for (uint32_t b = 0; b < FEATURE_DIM; b++) idf[b] = std::log((1.0 + N) / (1.0 + df[b])) + 1.0;
    std::vector<std::vector<float>> w(N);
    for (size_t i = 0; i < N; i++) {
        auto& v = res[i].vec;
        w[i].resize(v.size());
        double norm = 0;
        for (size_t j = 0; j < v.size(); j++) {
            double x = (1.0 + std::log((double)v[j].second)) * idf[v[j].first];
            w[i][j] = (float)x; norm += x * x;
        }
        norm = std::sqrt(norm);
        if (norm > 0) for (auto& x : w[i]) x = (float)(x / norm);
    }
    auto T4 = Clock::now();

    // ---- stage 5: chi-square feature selection (document presence vs class) -------------
    std::vector<double> chi2(FEATURE_DIM, 0.0);
    std::vector<uint32_t> cand;
    for (uint32_t b = 0; b < FEATURE_DIM; b++) {
        if (df[b] == 0) continue;
        cand.push_back(b);
        double chi = 0;
        for (size_t c = 0; c < C; c++) {
            double nc = class_n[c], n1 = cdf[c * FEATURE_DIM + b];
            double e1 = nc * df[b] / (double)N, e0 = nc * ((double)N - df[b]) / (double)N;
            if (e1 > 0) chi += (n1 - e1) * (n1 - e1) / e1;
            if (e0 > 0) chi += ((nc - n1) - e0) * ((nc - n1) - e0) / e0;
        }
        chi2[b] = chi;
    }
    size_t k = std::min(k_select, cand.size());
    auto better = [&](uint32_t a, uint32_t b) {            // chi2 desc, bucket asc: deterministic
        return chi2[a] != chi2[b] ? chi2[a] > chi2[b] : a < b;
    };
    std::partial_sort(cand.begin(), cand.begin() + k, cand.end(), better);
    std::vector<uint32_t> selected(cand.begin(), cand.begin() + k);
    std::sort(selected.begin(), selected.end());
    auto T5 = Clock::now();

    // =============================== outputs (not timed) =================================
    std::filesystem::create_directories(out_dir);
    std::vector<uint32_t> sel_pos(FEATURE_DIM, 0);          // bucket -> 1-based column
    for (size_t j = 0; j < selected.size(); j++) sel_pos[selected[j]] = (uint32_t)j + 1;

    {   std::ofstream f(out_dir + "/selected_features.txt");
        f << "# column\tbucket\tchi2\n";
        for (size_t j = 0; j < selected.size(); j++)
            f << (j + 1) << '\t' << selected[j] << '\t' << chi2[selected[j]] << '\n';
    }
    {   std::FILE* f = std::fopen((out_dir + "/features.svm").c_str(), "w");   // libsvm format
        for (size_t i = 0; i < N; i++) {
            std::fprintf(f, "%d", items[i].label);
            for (size_t j = 0; j < res[i].vec.size(); j++) {
                uint32_t col = sel_pos[res[i].vec[j].first];
                if (col) std::fprintf(f, " %u:%.9g", col, w[i][j]);
            }
            std::fputc('\n', f);
        }
        std::fclose(f);
    }
    {   std::FILE* f = std::fopen((out_dir + "/per_file.csv").c_str(), "w");
        std::fprintf(f, "idx,path,label,disk_bytes,bin_bytes,n_insn,nnz,t_read,t_opcode,t_byte,t_sparse\n");
        for (size_t i = 0; i < N; i++)
            std::fprintf(f, "%zu,%s,%d,%llu,%llu,%llu,%zu,%.9f,%.9f,%.9f,%.9f\n", i, items[i].path.c_str(),
                         items[i].label, (unsigned long long)items[i].disk_bytes,
                         (unsigned long long)res[i].bin_bytes, (unsigned long long)res[i].n_insn,
                         res[i].vec.size(), res[i].t_read, res[i].t_opcode, res[i].t_byte, res[i].t_sparse);
        std::fclose(f);
    }
    // checksum over the exact integer counts, in list order: the determinism / correctness fingerprint
    uint64_t chk = FNV_OFFSET;
    for (size_t i = 0; i < N; i++) {
        chk = fnv_u32(chk, (uint32_t)i);
        chk = fnv_u32(chk, (uint32_t)res[i].vec.size());
        for (auto& pr : res[i].vec) { chk = fnv_u32(chk, pr.first); chk = fnv_u32(chk, pr.second); }
    }
    if (dump_raw) {   // per file: u32 idx, u32 nnz, nnz x (u32 bucket, u32 count)
        std::FILE* f = std::fopen((out_dir + "/raw_counts.bin").c_str(), "wb");
        for (size_t i = 0; i < N; i++) {
            uint32_t hdr[2] = {(uint32_t)i, (uint32_t)res[i].vec.size()};
            std::fwrite(hdr, 4, 2, f);
            for (auto& pr : res[i].vec) { uint32_t pair[2] = {pr.first, pr.second}; std::fwrite(pair, 4, 2, f); }
        }
        std::fclose(f);
    }
    auto T6 = Clock::now();

    struct rusage ru; getrusage(RUSAGE_SELF, &ru);
    int cs_maj = 0, cs_min = 0; cs_version(&cs_maj, &cs_min);
    std::printf("STATS mode=%s files=%zu failed=%zu classes=%zu k=%zu disk_bytes=%llu bin_bytes=%llu "
                "insns=%llu nnz=%llu t_index=%.6f t_loop=%.6f t_read=%.6f t_opcode=%.6f t_byte=%.6f "
                "t_sparse=%.6f t_df=%.6f t_tfidf=%.6f t_select=%.6f t_total=%.6f t_write=%.6f "
                "peak_rss_mb=%.1f capstone=%d.%d checksum=%016llx\n",
                mode.c_str(), N, failed, C, k,
                (unsigned long long)[&] { uint64_t s = 0; for (auto& it : items) s += it.disk_bytes; return s; }(),
                (unsigned long long)bin_bytes, (unsigned long long)n_insn, (unsigned long long)nnz_total,
                secs(T0, T1), secs(T1, T2), s_read, s_opc, s_byte, s_sparse,
                secs(T2, T3), secs(T3, T4), secs(T4, T5), secs(T0, T5), secs(T5, T6),
                ru.ru_maxrss / 1024.0, cs_maj, cs_min, (unsigned long long)chk);
    return 0;
}
