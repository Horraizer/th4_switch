// Guest arc counters only. No host paths in the Switch session.
#include "app/app.h"
#include "core/log.h"
#include "host.h"
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <vector>
extern "C" {
#include <gcov.h>
extern const gcov_info* const __start_gcov_info[], *const __stop_gcov_info[];
}

namespace {
using Bytes = std::vector<unsigned char>;
using Clock = std::chrono::steady_clock;
std::mutex lock19;
Clock::time_point last;
std::string stem;
int slot;

void append(const void* data, unsigned n, void* arg) {
    auto& b = *static_cast<Bytes*>(arg);
    auto p = static_cast<const unsigned char*>(data);
    b.insert(b.end(), p, p+n);
}
void name(const char* file, void* arg) {
    const char* leaf = file ? file : "";
    for (auto p = leaf; *p; ++p) if (*p == '/' || *p == '\\') leaf = p+1;
    __gcov_filename_to_gcfn(leaf, append, arg);
}
void* allocate(unsigned n, void*) { return std::malloc(n); }

bool publish(const Bytes& b, const std::string& path) {
    std::string tmp = path + ".tmp";
    FILE* f = std::fopen(tmp.c_str(), "wb");
    if (!f) return false;
    bool ok = std::fwrite(b.data(), 1, b.size(), f) == b.size();
    if (std::fclose(f) || !ok) return false;
    f = std::fopen(tmp.c_str(), "rb");
    if (!f) return false;
    unsigned char buf[4096];
    for (size_t i = 0; ok && i < b.size(); i += sizeof buf) {
        size_t n = std::min(sizeof buf, b.size()-i);
        ok = std::fread(buf, 1, n, f) == n && !std::memcmp(buf, b.data()+i, n);
    }
    ok = ok && std::fgetc(f) == EOF && !std::ferror(f);
    if (std::fclose(f) || !ok) return false;
    // The opposite slot still holds the preceding verified snapshot.
    std::remove(path.c_str());
    return std::rename(tmp.c_str(), path.c_str()) == 0;
}
}

namespace host {
void PgoStart() {
    std::lock_guard guard(lock19);
    auto dir = app::ExeDir() / "pgo";
    std::error_code ec;
    std::filesystem::create_directories(dir, ec);
    auto count = __stop_gcov_info - __start_gcov_info;
    if (!ec && count == 126) {
        for (int i=1; i<=999; ++i) {
            auto s = (dir / ("session-" + std::to_string(i))).string();
            bool free = true;
            for (auto x : {"-0.pgo", "-1.pgo", "-0.pgo.tmp", "-1.pgo.tmp"}) {
                if (std::filesystem::exists(s+x, ec) || ec) free = false;
            }
            if (free) { stem = s; break; }
        }
    }
    last = Clock::now();
    LOGR("PGO generate %s: %d units, %s", THPS_PGO_ID, int(count),
         stem.empty() ? "DISABLED (directory, slots or unit count)" : stem.c_str());
}

void PgoDump(bool now) {
    std::lock_guard guard(lock19);
    if (stem.empty() || (!now && Clock::now()-last < std::chrono::seconds(60))) return;
    last = Clock::now();
    try {
        Bytes b;
        b.reserve(8u<<20);
        append("T4PGO19\n" THPS_PGO_ID, 72, &b);
        for (auto p=__start_gcov_info; p!=__stop_gcov_info; ++p)
            __gcov_info_to_gcda(*p, name, append, allocate, &b);
        uint32_t hash=2166136261u;
        for (auto x:b) hash=(hash^x)*16777619u;
        append(&hash, 4, &b);
        auto path = stem + (slot ? "-1.pgo" : "-0.pgo");
        bool ok = publish(b, path);
        LOGR("PGO %s %s (%lu bytes)", ok ? "verified" : "write FAILED",
             path.c_str(), (unsigned long)b.size());
        if (ok) slot ^= 1;
    } catch (...) { LOGR("PGO snapshot failed"); }
}
}
