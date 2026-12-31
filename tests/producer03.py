"""Compare actual queue deltas against a full state scan after each 4928 setter."""
from pathlib import Path
import os
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
q = Path("work/runtime/gpu/render_thread.cpp").read_text("ascii")
d = Path("work/runtime/xdk/d3d8.cpp").read_text("ascii")


def part(text, start, end):
    i = text.index(start)
    return text[i:text.index(end, i)]


probe = r"""
#include <cassert>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <smmintrin.h>
#include <type_traits>
#include "gpu/state.h"
using namespace gpu;
State g_state;
namespace d3d { gpu::State& State() { return g_state; } }
namespace gpu { void ApplyPixelConstants(State&, uint32_t, uint32_t) {} }
static std::recursive_mutex g_lock;
namespace kernel { struct Args; }
using Args = std::array<uint32_t, 3>;
#define HLE_STDCALL(name,n) int name(Args a)
#define HLE_WRAP(name,n) void name(Args a)
static uint8_t buf[4096];
constexpr uint32_t kDevice = 0, kDevTransforms = 2048;
void* HostPtr(uint32_t at) { return buf + at; }
uint32_t R32(uint32_t at) { return at; }
float GF(uint32_t at) { return float(at); }
float ArgF(Args a, size_t i) { return float(a[i]); }
""" + part(d, "template<class Args>\nstatic inline std::array<uint32_t, 3> DrawWords13(",
           "HLE_STDCALL(D3DDevice_SetStreamSource,") + \
    part(d, "float ZScale(", "    // the viewport as") + "\n}\n" + \
    part(d, "HLE_STDCALL(D3DDevice_SetViewport,", "// render states") + \
    part(d, "HLE_STDCALL(D3DDevice_SetTransform,", "// resources in use") + \
    part(d, "HLE_STDCALL(D3DDevice_SetPixelShaderConstant,", "// drawing") + \
    part(q, "struct Range {", "using Clock =") + r"""
struct Probe {
    std::vector<Range> ranges_ = StateRanges();
    State sent_;
    struct Batch { std::vector<uint8_t> bytes; } batch;
    Batch* cur_ = &batch;
    bool audit_state_ = false;
    mutable uint64_t audit_saved_ = 0, audit_checked_ = 0;
    static void RequireQuad(bool good, const char*) { assert(good); }
    struct QuadResources { uint8_t rec[240]{}; uint64_t epoch = 0; bool feedback = false; } last_quad_;
""" + part(q, "    bool previous_device_", "    void TrackDraw(") + \
    part(q, "    bool MatchesQuad(", "    bool DrawLists(") + \
    part(q, "    void Delta(", "    // what changed since") + r"""
    size_t send(const State& s, bool full) {
        batch.bytes.clear();
        const auto* sent = reinterpret_cast<const uint8_t*>(&sent_);
        const auto* now = reinterpret_cast<const uint8_t*>(&s);
        size_t bytes = 0;
        if (full) previous_device_ = false;
""" + part(q, "            VisitRanges(s, [&](size_t off, size_t len) {",
           "#ifndef __SWITCH__\n            if (audit_state_) for").replace(
               "if (len >= 256", "bytes += len; if (len >= 256") + r"""
        return bytes;
    }
};
int main() {
    Probe fast, full;
    auto check = [&](const State& s, bool changed) {
        bool match = fast.MatchesQuad(s, {});
        size_t bytes = fast.send(s, false);
        full.send(s, true);
        assert(fast.batch.bytes == full.batch.bytes);
        assert(changed == !full.batch.bytes.empty() && match == !changed);
        for (auto r : fast.ranges_)
            assert(!std::memcmp((char*)&s + r.off, (char*)&fast.sent_ + r.off, r.len));
        CleanState();
        return bytes;
    };
    TouchAllState();
    size_t all = check(g_state, false);
    size_t cold = check(g_state, false);
    size_t old = all - sizeof(g_state.simple) - sizeof(g_state.vsc);
    assert(old >= cold + 2000);
    std::memset(buf, 7, sizeof(buf));
    for (unsigned i = 0; i < 10; ++i) {
        D3DDevice_SetTransform({i, 64});
        check(g_state, i <= 6);
    }
    D3DDevice_SetMaterial({64}); check(g_state, true);
    for (unsigned i = 0; i < 8; ++i) {
        D3DDevice_SetLight({i, 64}); check(g_state, true);
        D3DDevice_LightEnable({i, 1}); check(g_state, true);
    }
    D3DDevice_SetPixelShaderConstant({0, 64, 16}); check(g_state, true);
    buf[79] ^= 1;
    D3DDevice_SetPixelShaderConstant({15, 64, 2}); check(g_state, true);
    D3DDevice_SetScissors({8, 0, 64}); check(g_state, true);
    D3DDevice_SetViewport({64}); check(g_state, true);
    g_own_constants = true;
    g_state.zs.format = 0x2c00;
    g_state.zs.header = 1;
    fast.sent_.zs = full.sent_.zs = g_state.zs;
    UpdateViewportConstants(); check(g_state, true);
    D3DDevice_SetScreenSpaceOffset({3, 5}); check(g_state, true);
    g_state.rs[92]++; check(g_state, true);
    g_state.tss[3][0]++; check(g_state, true);
    g_state.base_vertex++; check(g_state, true);
    State other = g_state;
    other.vattr[15][3] += 1;
    assert(check(other, true) == all);
    assert(check(g_state, true) == all);
    g_state = State{};
    TouchAllState();
    fast.sent_.zs = full.sent_.zs = {};
    assert(check(g_state, true) == all);
    assert(check(g_state, false) == cold);
    std::printf("PASS stable plain state bytes per visit: %zu -> %zu\n", old, cold);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-producer03-") as tmp:
    exe = Path(tmp) / "probe.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-msse4.1", "-Iwork/runtime", "-x", "c++", "-", "-o", str(exe)],
                   input=probe.encode("ascii"), check=True)
    subprocess.run([exe], check=True, timeout=15)
