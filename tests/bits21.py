"""Compare both readers, including the refill callback and overlapping bytes."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
os.chdir(root)
sys.path.insert(0, str(root / "tools"))
import bits21

s = Path("work/generated/x86_recomp.94.cpp").read_text("ascii")
assert bits21.overlay(s) == s
try:
    bits21.overlay(s.replace("// 0012CD64 lea", "// 0012CD64 changed"))
except ValueError:
    pass
else:
    raise AssertionError("unexpected reader accepted")
functions = ""
for pc, _, _, _ in bits21.PINS:
    functions += s[s.index("X86_FUNC(__imp__sub_" + pc + ")"):s.index("X86_WEAK_FUNC(sub_" + pc + ",")]

src = r"""
#include "cpu/x86_ops.h"
#include <cstdio>
#include <cstdlib>
#include <cassert>
#include <array>
#include <chrono>
#include <algorithm>

static uint32_t calls, err;
static X86Context seen;
static std::array<uint8_t, 4096> snapshot;
X86_FUNC(sub_0012C9BB) {
    seen = ctx;
    memcpy(snapshot.data(),base,4096);
    ++calls;
    X86_MEM32(ctx.esi+0x24u)=27;
    ctx.eax=err;
    ctx.esp+=12;
}
#define THPS_REFERENCE_BITS21
""" + functions.replace("__imp__", "original_") + """
#undef THPS_REFERENCE_BITS21
""" + bits21.HELPER + functions + r"""
using Fn = void(*)(X86Context&,uint8_t*);
static Fn calls21[2][2]={{original_sub_0012CC27,__imp__sub_0012CC27},
                          {original_sub_0012CD1A,__imp__sub_0012CD1A}};
static uint32_t rng=37;
static uint32_t bits(){
    rng^=rng<<13; rng^=rng>>17; rng^=rng<<5; return rng;
}
static void compare(unsigned reader,unsigned it) {
    X86Context x{};
    for(unsigned i=0;i<8;i++) x.st[i]=bits();
    x.eax=bits(); x.ebx=bits(); x.ecx=bits(); x.edx=bits();
    x.esi=bits(); x.edi=bits(); x.ebp=bits();
    x.cf=bits()&1; x.zf=bits()&1; x.pf=bits()&1;
    const uint32_t stack=x.esp=2048+(it&3);
    std::array<uint8_t,4096> a{};
    auto* base=a.data();
    uint32_t data=(it%5==0)?stack-(it%4)*4-24:1024+it%4;
    uint32_t cursor=256;
    if(it%3==0)cursor=data+24+it%16;
    if(it%7==0)cursor=stack-16+it%12;
    for(unsigned i=0;i<8;i++)a[256+i]=bits();
    X86_MEM32(data+24)=cursor;
    X86_MEM32(data+28)=it%9==0?0x80000000u:bits()%8;
    X86_MEM32(data+32)=bits();
    X86_MEM32(data+36)=(it/4)%38;
    // When the saves overlap the cursor or byte count, keep every
    // potentially consumed input pointer within the fixture.
    if(data+24==stack-4)x.ebp=cursor;
    if(data+24==stack-8)x.esi=cursor;
    if(data+24==stack-12)x.ebx=cursor;
    X86_MEM32(stack+4)=data;
    X86_MEM32(stack+8)=bits()%40;
    X86_MEM32(stack+12)=it%3==0?stack-4:512;
    err=(it%2)?0x80040004u:0;
    auto b=a;
    X86Context y=x;
    calls=0;
    calls21[reader][0](x,a.data());
    auto save=seen;
    auto copy=snapshot;
    auto count=calls;
    calls=0;
    calls21[reader][1](y,b.data());
    assert(calls==count && calls<=1);
    if(calls)assert(!memcmp(&save,&seen,sizeof(seen)) && copy==snapshot);
    assert(!memcmp(&x,&y,sizeof(x)) && a==b);
}
static double bench(Fn fn,unsigned available) {
    std::array<uint8_t,4096> a{};
    auto* base=a.data();
    X86Context c{};
    X86_MEM32(2052)=1024; X86_MEM32(2056)=7; X86_MEM32(2060)=512;
    X86_MEM32(1056)=0xc2a6u;
    const auto start=std::chrono::steady_clock::now();
    for(unsigned i=0;i<300000;i++) {
        c.esp=2048; X86_MEM32(1048)=256; X86_MEM32(1052)=6;
        X86_MEM32(1060)=available;
        fn(c,base);
    }
    return std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-start).count()/300000;
}
int main() {
    for(unsigned k=0;k<2;k++)for(unsigned i=0;i<20000;i++) compare(k,i);
    puts("PASS 40000 reader comparisons, callbacks, input alias and saved stack words");
    for(unsigned k=0;k<2;k++)for(unsigned n:{0u,17u,25u}) {
        double val[2][9];
        for(unsigned j=0;j<9;j++) for(unsigned a=0;a<2;a++) {
            unsigned i=(j+a)%2; val[i][j]=bench(calls21[k][i],n);
        }
        for(auto& row:val)std::sort(row,row+9);
        printf("reader %u bits %u old %.2f new %.2f ns\n",k,n,val[0][4],val[1][4]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="bits21-") as d:
    exe = Path(d, "test.exe")
    subprocess.run(["g++", "-std=c++20", "-O2", "-fno-strict-aliasing", "-Iwork/runtime",
                    "-x", "c++", "-", "-o", exe], input=src.encode("ascii"), check=True)
    subprocess.run([exe], check=True)
