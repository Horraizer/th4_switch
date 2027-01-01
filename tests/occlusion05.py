"""Compare the actual 4928 sphere/plane routine with and without its fast path."""
from pathlib import Path
import os
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])


def function(unit, address):
    s = Path(f"work/generated/x86_recomp.{unit}.cpp").read_text("ascii")
    start = s.index(f"X86_FUNC(__imp__sub_{address})")
    return s[start:s.index(f"X86_WEAK_FUNC(sub_{address},", start)]


body = function(16, "0003A350")
include = '#include "occlusion05.inc"'
assert body.count(include) == body.count("thps_occ_hit:") == 1
extra = '#include "visibility23.inc"'
assert body.count(extra) == 1
original = body.replace(extra, "").replace(include, "").replace("thps_occ_hit:", "").replace("__imp__sub_0003A350", "baseline")
fast = Path("tools/occlusion05.inc").read_text("ascii")
assert Path("work/generated/occlusion05.inc").read_text("ascii") == fast
source = r"""
#include "cpu/x86_ops.h"
#include <cassert>
#include <cstdio>
#include <cstring>
#include <vector>
#include <cstdlib>
#include <chrono>
""" + function(92, "0012628D") + Path("tools/point04.inc").read_text("ascii") + original + body + r"""
static uint32_t seed = 13;
static uint32_t bits() {
    seed ^= seed<<13;
    seed ^= seed>>17;
    return seed ^= seed<<5;
}
static unsigned tests, hits;
static constexpr uint32_t table = 0x25bda4;
static std::vector<uint8_t> a(0x300000), b(a.size());

static void setup(X86Context& ctx, uint8_t* base, unsigned n, unsigned mode, unsigned pc, unsigned top) {
    ctx.esp = 2048;
    ctx.fcw = uint16_t((pc<<8) | 127);
    ctx.fsw = uint16_t(bits());
    ctx.top = top;
    ctx.ebx = bits();
    ctx.edi = bits();
    ctx.esi = bits();
    ctx.eax = bits();
    ctx.cf = bits()&1;
    ctx.zf = bits()&1;
    for (double& st : ctx.st) st = double(int(bits()));
    X86_MEM32(0x25bd9c) = n;
    X86_MEM32(0x25bd98) = bits()%3;
    X86_MEM32(0x2699e8) = mode==2 ? 320 : 0;
    X86_MEM32(2052) = mode==6 ? 2028 : 64;
    X86_MEM32(2056) = mode==1 ? bits() : 0x3f800000;
    X86_MEM32(2060) = bits();
    for (unsigned i=0; i<16; ++i) {
        X86_MEMF32(320+i*4) = float(int(bits()))*1e-8f;
        X86_MEMF32(64+i*4) = float(int(bits()))*1e-8f;
    }
    for (unsigned i=0; i<n; ++i) {
        for (unsigned j=0; j<20; ++j) {
            auto p = table+i*92+4*j;
            if (mode==1) X86_MEM32(p) = bits();
            else if (mode>=3 && mode<=5) {
                // On the boundary, or one ULP to either side, on the last plane.
                X86_MEM32(p) = j%4==3 ? (j==19 ? 0x3f800000+mode-4 : 0x40000000) : 0;
            } else X86_MEMF32(p) = float(int(bits()))*1e-7f;
        }
        X86_MEM32(table+i*92+80) = bits();
    }
    if (mode == 7 && n) X86_MEM32(table+8) = 0x7fc12345;
}

static void check(unsigned n, unsigned mode, unsigned pc, unsigned top) {
    X86Context ctx{}, other{};
    setup(ctx,a.data(),n,mode,pc,top);
    std::memcpy(&other,&ctx,sizeof(ctx));
    std::memcpy(b.data(),a.data(),2200);
    std::memcpy(b.data()+0x25bd98,a.data()+0x25bd98,6200);
    std::memcpy(b.data()+0x2699e8,a.data()+0x2699e8,4);
    baseline(ctx,a.data());
    __imp__sub_0003A350(other,b.data());
    if (std::memcmp(&ctx,&other,sizeof(ctx)) || std::memcmp(a.data(),b.data(),2200) ||
        std::memcmp(a.data()+0x25bd98,b.data()+0x25bd98,6200)) {
        std::fprintf(stderr,"FAIL n=%u mode=%u pc=%u top=%u case=%u\n",n,mode,pc,top,tests);
        std::abort();
    }
    if (n && mode>=3 && mode<=5) assert((ctx.eax&255) == (mode==5));
    hits += ctx.eax&1;
    ++tests;
}

int main() {
    for (unsigned top=0; top<8; ++top) for (unsigned pc=0; pc<4; ++pc) {
        for (unsigned mode=0; mode<8; ++mode) {
            for (unsigned i=0; i<128; ++i) check(i%25,mode,pc,top);
            for (unsigned n:{64,65}) check(n,mode,pc,top);
        }
    }
    assert(hits && hits < tests);
    std::printf("PASS visibility CPU, hit counters, stack: %u cases, %u hits\n",tests,hits);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-occ-") as tmp:
    exe = Path(tmp) / "occ.exe"
    for level in ["-O1", "-O2"]:
        subprocess.run(["g++", "-std=c++20", level, "-fno-strict-aliasing", "-ffp-contract=off",
                        "-Iwork/runtime", "-Iwork/generated", "-x", "c++", "-", "-o", exe],
                       input=source.encode("ascii"), check=True)
        subprocess.run([exe], check=True, timeout=50)
