"""Compile-time command trace of the generated Draw with instrumented deko calls."""
from pathlib import Path
import os
import subprocess

os.chdir(Path(__file__).resolve().parents[1])

s = Path("work/switch/deko.cpp").read_text("ascii")
lines = [line.strip() for line in s.splitlines()]
for marker, count in [("bindings_.Reset();", 8), ("bind_gen_++;", 2), ("dkCmdBufPushData(", 2),
                      ("core_.EndWork();", 2), ("core_.SubmitPartial();", 1), ("sh.ok = core_.LoadShader", 1)]:
    sites = [i for i, line in enumerate(lines) if line.startswith(marker)]
    assert len(sites) == count and all(lines[i-1] == "dynamic_.Reset();" for i in sites), marker
for name in ("BeforeCopy", "Hazard", "Copy"):
    body = s.split("void DekoBackend::" + name + "(", 1)[1].split("\n}", 1)[0]
    assert body.splitlines()[1 + (name == "Copy")].strip() == "dynamic_.Reset();", name

def part(start, end):
    i = s.index(start)
    return s[i:s.index(end, i)]

program = """
#include "tools/hud.h"
#include <algorithm>
#include <array>
#include <cstdint>
using DkGpuAddr = uint64_t;
using DkResHandle = uint32_t;
enum DkStage { DkStage_Vertex, DkStage_Fragment };
constexpr int kUboRange = 3072;
struct Trace {
    int seq = 0;
    constexpr void emit(int n) { seq = seq * 10 + n; }
    constexpr void dkCmdBufBindUniformBuffer(int, DkStage st, int i, DkGpuAddr, int) {
        emit(1 + 2 * st + i);
    }
    constexpr void dkCmdBufBindTextures(int, DkStage, int, const DkResHandle*, int) { emit(5); }
    constexpr void SetViewport(float,float,float,float) { emit(6); }
    constexpr void SetScissor(int,int,int,int) { emit(7); }
""" + part("    struct Dynamic {", "    uint64_t pipeline_hits_").replace("void Reset()", "constexpr void Reset()") + """
    constexpr int draw(bool reuse, DkGpuAddr a, DkGpuAddr b, std::array<DkResHandle,4> tex,
                       float W=720, float H=480, int x0=0, int y0=0, int x1=20, int y1=20, bool hud=false) {
        seq = 0;
        int cmd = 0;
        auto canvas = thps::Layout(W, hud, 640, 480, 0x144, true, false, false);
        struct Upload { DkGpuAddr gpu; } vc{a}, dc{b};
""" + part("    const bool same = reuse", "    phase(kPhPipeline)") + part(
    "    if (!same || dynamic_.w", "    // STREET: host pixel centres") + part(
    "    const std::array<int32_t, 4> clip", "    // one buffer per call") + """
        return seq;
    }
};
constexpr bool test() {
    Trace t;
    std::array<DkResHandle,4> tex{1,2,3,4};
    constexpr DkGpuAddr a = (1ull << 32) + 1;
    if (t.draw(true,1,2,tex) != 1234567 || t.draw(true,1,2,tex) != 0) return false;
    if (t.draw(true,a,2,tex) != 13 || t.draw(true,a,3,tex) != 24) return false;
    for (auto& handle : tex) {
        handle ^= 0x80000000u;
        if (t.draw(true,a,3,tex) != 5) return false;
    }
    if (t.draw(true,a,3,tex,800) != 6 || t.draw(true,a,3,tex,800,600,-1) != 6) return false;
    if (t.draw(true,a,3,tex,800,600,1) != 7) return false;
    if (t.draw(false,a,3,tex,800,600,1) != 1234567) return false;
    if (t.draw(true,a,3,tex,800,600,1,0,20,20,true) != 6) return false;
    if (t.dynamic_.w != 600 || t.dynamic_.x != 100) return false;
    if (t.draw(true,a,3,tex,800,600,1) != 6) return false;
    t.dynamic_.Reset();
    return t.draw(true,a,3,tex,800,600,1) == 1234567;
}
static_assert(test());
"""
subprocess.run(["g++", "-std=c++20", "-pipe", "-fsyntax-only", "-x", "c++", "-"],
               input=program.encode("ascii"), check=True)
print("PASS dynamic command trace and invalidation")
