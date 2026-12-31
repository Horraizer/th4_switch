"""Compare the actual translated 4928 transform and its native replacement."""
from pathlib import Path
import os
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
game = Path("work/generated/x86_recomp.92.cpp").read_text("ascii")
start = game.index("X86_FUNC(__imp__sub_0012628D)")
end = game.index("X86_WEAK_FUNC(sub_0012628D,", start)
hooks = Path("work/src/hooks.cpp").read_text("ascii")
fast = Path("tools/point04.inc").read_text("ascii")
assert hooks.endswith(fast)
source = r"""
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <vector>
#include <chrono>
#include "cpu/x86_ops.h"
""" + game[start:end] + fast + r"""
static uint32_t seed = 928;
static uint32_t bits() {
    seed ^= seed<<13;
    seed ^= seed>>17;
    return seed ^= seed<<5;
}
static unsigned tested;
static void check(uint32_t src, uint32_t mat, uint32_t dst, unsigned pc, unsigned top, bool wild, uint32_t stack=512) {
    static std::vector<uint8_t> a(0x4000800), b(a.size());
    uint8_t* base = a.data();
    X86Context ctx{}, other{};
    ctx.esp = stack;
    ctx.fcw = uint16_t((pc<<8) | 127);
    ctx.fsw = uint16_t(bits());
    ctx.top = top;
    ctx.eax = bits();
    ctx.cf = bits()&1;
    ctx.zf = bits()&1;
    for (double& st : ctx.st) st = double(int(bits()));
    for (unsigned i=0; i<19; ++i) {
        uint32_t at = i<16 ? mat+4*i : src+4*(i-16);
        if (wild) X86_MEM32(at) = bits();
        else X86_MEMF32(at) = float(int32_t(bits())) / 3317.0f;
    }
    X86_MEM32(stack+4) = dst;
    X86_MEM32(stack+8) = src;
    X86_MEM32(stack+12) = mat;
    const size_t edge = 0x3ffff00;
    std::memcpy(b.data(), base, 1024);
    std::memcpy(b.data()+edge, base+edge, 512);
    std::memcpy(&other, &ctx, sizeof(ctx));
    __imp__sub_0012628D(ctx, base);
    sub_0012628D(other, b.data());
    if (std::memcmp(&ctx, &other, sizeof(ctx)) || std::memcmp(base,b.data(),1024) ||
        std::memcmp(base+edge,b.data()+edge,512)) {
        std::fprintf(stderr, "FAIL case %u pc %u top %u %x %x %x\n", tested,pc,top,src,mat,dst);
        std::abort();
    }
    ++tested;
}
int main() {
    for (unsigned top=0; top<8; ++top) for (unsigned pc=0; pc<4; ++pc) {
        for (unsigned i=0; i<4096; ++i) {
            uint32_t src=32+(bits()&15), mat=96+(bits()&15);
            uint32_t loc[] = {src,mat,mat+8,516,520,524,256,301};
            check(src,mat,loc[i%8],pc,top,i%3==0);
        }
        for (unsigned i=1; i<=64; ++i) check(32,0x4000000-i,256,pc,top,false);
        for (unsigned i=1; i<=16; ++i) {
            check(32,96,256,pc,top,false,0x4000000-i);
            check(0x4000000-i,96,256,pc,top,false);
        }
        for (unsigned i=1; i<=16; ++i) check(32,96,0x4000000-i,pc,top,false);
    }
    std::printf("PASS transform full CPU and memory checks: %u\n", tested);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-point-") as tmp:
    exe = Path(tmp) / "point.exe"
    for level in ["-O1", "-O2"]:
        subprocess.run(["g++", "-std=c++20", level, "-fno-strict-aliasing", "-ffp-contract=off",
                        "-Iwork/runtime", "-Iwork/generated", "-x", "c++", "-", "-o", exe],
                       input=source.encode("ascii"), check=True)
        subprocess.run([exe], check=True, timeout=50)
