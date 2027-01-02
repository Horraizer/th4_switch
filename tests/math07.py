"""Compare the prepared math hooks with the same 4928 routines minus the hooks."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])


def function(unit, code):
    s = Path(f"work/generated/x86_recomp.{unit}.cpp").read_text("ascii")
    i = s.index(f"X86_FUNC(__imp__sub_{code})")
    return s[i:s.index(f"X86_WEAK_FUNC(sub_{code},", i)]


source = r"""
// Exercise sphere07.inc on both ordinary and world-transformed points.
// tests/scene23.py separately compares the combined projection gates.
#define THPS_REFERENCE_SCENE23
#include "cpu/x86_ops.h"
#include <array>
#include <vector>
#include <chrono>
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cassert>
static unsigned matrices, spheres;
""" + function(92, "0012628D") + Path("tools/point04.inc").read_text("ascii")
for unit, address, name, counter, anchor in [
    (17, "0003C290", "sphere", "spheres", "    x87_compare(ctx, lhs, rhs);"),
    (92, "00126A5B", "matrix", "matrices", "        ctx.ecx += 64;"),
]:
    body = function(unit, address)
    include = f'#include "{name}07.inc"'
    assert body.count(include) == 1
    inc = Path("tools", name + "07.inc").read_text("ascii")
    assert Path("work/generated", name + "07.inc").read_text("ascii") == inc
    assert inc.count(anchor) == 1
    old = body.replace(include, "").replace("__imp__sub_" + address, name + "_old")
    new = body.replace("__imp__sub_" + address, name + "_new")
    if "--bench" not in sys.argv:
        new = new.replace(include, inc.replace(anchor, "++" + counter + ";\n" + anchor))
    if name == "matrix":
        # With two NaN inputs x86 GCC can swap operand order when it
        # emits two copies of the same scalar fallback. With table address
        # translation, use one fallback body for both calls and toggle
        # just the hook at runtime. Still check every bit of all results.
        # Also rerun the original two-body test with the pre-table mapper.
        shared = body.replace("__imp__sub_" + address, "matrix_both")
        shared = shared.replace("X86_FUNC(matrix_both)",
                                'extern "C" [[gnu::noinline]] void matrix_both(X86Context& __restrict ctx, uint8_t* base)')
        assert "void matrix_both(" in shared
        hook = inc if "--bench" in sys.argv else inc.replace(anchor, "++matrices;\n" + anchor)
        shared = shared.replace(include, "if (enable_hook26) {\n" + hook + "\n}")
        source += "#ifdef THPS_REFERENCE_ADDRESS26\n" + old + new
        source += "#else\nstatic volatile bool enable_hook26;\n" + shared + r"""
X86_FUNC(matrix_old) {
    enable_hook26 = false;
    const unsigned before = matrices;
    matrix_both(ctx, base);
    assert(matrices == before);
}
X86_FUNC(matrix_new) {
    enable_hook26 = true;
    matrix_both(ctx, base);
}
#endif
"""
    else:
        source += old + new
source += r"""
static uint32_t seed = 71;
static uint32_t bits() {
    seed ^= seed<<13;
    seed ^= seed>>17;
    return seed ^= seed<<5;
}
static constexpr size_t edge = 0x3ffff00;
static std::vector<uint8_t> a(edge+1024), b(a.size());
static void compare(bool sphere, unsigned i) {
    uint8_t* base = a.data();
    X86Context ctx{}, other{};
    ctx.eax=bits(); ctx.ebp=bits(); ctx.ebx=bits(); ctx.esi=bits(); ctx.edi=bits();
    ctx.cf=bits()&1; ctx.pf=bits()&1; ctx.of=bits()&1;
    ctx.top=i&7;
    ctx.fcw=uint16_t(((i>>3)&3)*256+127);
    ctx.fsw=uint16_t(bits());
    for (auto& v:ctx.st) v=double(int32_t(bits()));
    const unsigned mode=(i>>5)%16;
    ctx.esp=2048;
    auto value=[&]() -> uint32_t {
        if (mode==14) return bits();
        if (mode==15) return 0x7fc00001;
        float x=mode==0 ? 0.0f : float(int32_t(bits()))/134217728.0f;
        uint32_t u; std::memcpy(&u,&x,4); return u;
    };
    if (sphere) {
        for (unsigned n=0; n<16; ++n) {
            X86_MEM32(0x25bae8+4*n)=value();
            X86_MEM32(320+4*n)=value();
        }
        X86_MEM32(0x2699e8)=(i&512)?320:0;
        X86_MEM32(0x2699f0)=bits();
        X86_MEM32(0x25bb80)=value();
        for (unsigned n=0; n<4; ++n) X86_MEM32(0x25bc54+4*n)=value();
        if (mode==11) ctx.esp=0x2699f0+8;
        X86_MEM32(ctx.esp+4)=mode==12 ? ctx.esp-16 : 64;
        X86_MEM32(ctx.esp+8)=value();
        for (unsigned j=0;j<3;j++) X86_MEM32(64+4*j)=value();
    } else {
        uint32_t left=64+(bits()&7), right=256+(bits()&7);
        if (mode==10) left=0x4000000-(bits()&63);
        if (mode==11) right=0x4000000-(bits()&63);
        for (unsigned n=0;n<16;n++) {
            X86_MEM32(left+4*n)=value();
            X86_MEM32(right+4*n)=value();
        }
        if (mode==6) left=right;
        uint32_t out[]={512,left,right,left+1,left-7,right+4,right,2000,2052,0x3ffffe7,
                        512,left,512,left,512,left};
        X86_MEM32(ctx.esp+4)=out[mode];
        X86_MEM32(ctx.esp+8)=left;
        X86_MEM32(ctx.esp+12)=right;
    }
    constexpr size_t offsets[]={0,0x25ba00,0x269800,edge};
    constexpr size_t lengths[]={2304,768,768,512};
    for (int k=0;k<4;k++) std::memcpy(b.data()+offsets[k],base+offsets[k],lengths[k]);
    std::memcpy(&other,&ctx,sizeof(ctx));
    (sphere?sphere_old:matrix_old)(ctx,base);
    (sphere?sphere_new:matrix_new)(other,b.data());
    bool same=!std::memcmp(&ctx,&other,sizeof(ctx));
    for (int k=0;k<4;k++) same &= !std::memcmp(b.data()+offsets[k],base+offsets[k],lengths[k]);
    if (!same) {
        std::fprintf(stderr,"FAIL sphere=%u case=%u mode=%u ax=%x/%x top=%u/%u\n",
                     unsigned(sphere),i,mode,ctx.eax,other.eax,ctx.top,other.top);
        std::abort();
    }
}
#ifdef BENCH
static void bench(bool sphere) {
    uint8_t* base=a.data();
    X86Context ctx{};
    ctx.fcw=0x37f;
    for(unsigned i=0;i<16;i++){
        X86_MEMF32(0x25bae8+4*i)=X86_MEMF32(64+4*i)=float(!(i%5));
        X86_MEMF32(256+4*i)=float(!(i%5));
    }
    X86_MEM32(0x2699e8)=0;
    X86_MEMF32(0x25bb80)=1;
    for(unsigned j=0;j<4;j++)X86_MEMF32(0x25bc54+4*j)=1;
    X86_MEM32(2052)=64;
    X86_MEM32(2056)=sphere ? 0x40000000 : 64;
    X86_MEM32(2060)=256;
    double t[2][7];
    for(int run=0;run<7;run++)for(int k=0;k<2;k++){
        int f=(k+run)&1;
        X86Func* fn=sphere?(f?sphere_new:sphere_old):(f?matrix_new:matrix_old);
        const int n=250000;
        auto start=std::chrono::steady_clock::now();
        for(int j=0;j<n;j++){
            ctx.esp=2048;
            if(sphere)X86_MEMF32(72)=float((j&7)-5);
            fn(ctx,base);
        }
        t[f][run]=std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-start).count()/n;
    }
    for (auto& v:t) std::sort(v,v+7);
    std::printf("%s old/new %.2f/%.2f ns\n",sphere?"sphere":"matrix",t[0][3],t[1][3]);
}
#endif
int main() {
    for (unsigned i=0;i<32768;i++) {compare(true,i);compare(false,i);}
#ifdef BENCH
    bench(false);
    bench(true);
#else
    assert(matrices>4000 && spheres>10000);
    std::printf("PASS 65536 CPU and memory comparisons, fast matrix %u sphere %u\n",matrices,spheres);
#endif
}
"""
with tempfile.TemporaryDirectory(prefix="th4-math07-") as tmp:
    exe = Path(tmp) / "math.exe"
    for level, reference in [(o, r) for o in ("-O1", "-O2") for r in (False, True)]:
        print(level, "reference mapping" if reference else "table mapping", flush=True)
        flags = ["-DBENCH"] if "--bench" in sys.argv else []
        if reference:
            flags.append("-DTHPS_REFERENCE_ADDRESS26")
        subprocess.run(["g++", "-std=c++20", level, "-ffp-contract=off", "-fno-strict-aliasing",
                        "-Iwork/runtime", "-Iwork/generated", *flags, "-x", "c++", "-", "-o", exe],
                       input=source.encode("ascii"), check=True)
        subprocess.run([exe], check=True, timeout=40)
