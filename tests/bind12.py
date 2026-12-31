"""Compare full 4928 texture-helper state, stack, memory and downstream calls."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import bind12 as patch

unit = Path("work/generated/x86_recomp.16.cpp").read_text("ascii")
assert unit.count(patch.CHECK) == unit.count(patch.JOIN) == 1
raw = unit.replace(patch.CHECK, "").replace(patch.JOIN, "")
assert patch.overlay(raw, str.replace) == patch.overlay(unit, str.replace) == unit
for bad in (unit.replace(patch.JOIN, ""), raw.replace("0003B28C push edi", "bad")):
    assert bad not in (unit, raw)
    try:
        patch.overlay(bad, str.replace)
    except ValueError:
        continue
    raise AssertionError("Accepted changed translation")


def body(text, name):
    fn = "__imp__sub_0003B280"
    return text[text.index("X86_FUNC(" + fn):text.index("X86_WEAK_FUNC(sub_0003B280,")].replace(fn, name)


cpp = r"""
#include "stack10.h"
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <vector>
static std::vector<uint32_t> calls;
static bool trace = true;
static void stub(X86Context& ctx, uint8_t* base, unsigned pc) {
    if (trace) {
        calls.push_back(pc);
        for (auto x : {ctx.esp,ctx.esi,ctx.edi,ctx.eax,ctx.cf,ctx.zf,ctx.pf,ctx.of,ctx.sf})
            calls.push_back(x);
        for (unsigned i=0;i<5;++i) calls.push_back(X86_MEM32(ctx.esp+i*4));
    }
    ctx.eax=pc;
    ctx.esp+=12;
}
X86_FUNC(sub_00118990) { stub(ctx,base,1); }
X86_FUNC(sub_00118B40) { stub(ctx,base,2); }
""" + body(raw, "prior") + body(unit, "current") + r"""
int main(){
    std::vector<uint8_t> a(0x4000800), b(a.size());
    uint8_t* base=a.data();
    constexpr auto slot=0x25bcacu;
    unsigned calls_seen=0, hits=0, checks=0;
    for (auto esp : {512u,513u,slot,slot+4,slot+8,slot+12,0x3fffff4u,
                     0x3fffff5u,0x4000000u,0x4000004u,0x4000008u}) {
        for (unsigned i=0;i<512;++i) {
            X86Context x{},y{};
            x.esp=esp;
            x.eax=~i; x.esi=i*77; x.edi=i+2; x.ecx=0xabcdef00;
            x.cf=i&1; x.zf=(i>>1)&1; x.pf=(i>>2)&1;
            x.sf=(i>>3)&1; x.of=(i>>4)&1;
            y=x;
            auto stage=(i>>5)%8;
            X86_MEM32(slot+4*stage)=i;
            X86_MEM32(esp+4)=stage;
            X86_MEM32(esp+8)=(i&4)?i:i+1;
            X86_MEM32(esp+12)=(i&8)?0:128;
            for(auto area : {slot-32,esp-32}) std::memcpy(b.data()+area,base+area,64);
            calls.clear();
            prior(x,base);
            const auto expected=calls;
            calls.clear();
            current(y,b.data());
            assert(!std::memcmp(&x,&y,sizeof(x)) && calls==expected);
            for(auto area : {slot-32,esp-32})
                assert(!std::memcmp(base+area,b.data()+area,64));
            if(calls.empty()) ++hits; else ++calls_seen;
            ++checks;
        }
    }
    assert(hits && calls_seen);
    printf("PASS %u comparisons, %u hits, %u changes, stack aliases and split windows\n",checks,hits,calls_seen);
    trace=false;
    for (unsigned changing : {0u,1u}) {
        double results[2][7];
        for(unsigned r=0;r<7;++r) for(unsigned k=0;k<2;++k){
            X86Context ctx{};
            unsigned f=(k+r)&1;
            X86Func* fn=f?current:prior;
            X86_MEM32(slot)=256; X86_MEM32(516)=0; X86_MEM32(524)=0;
            auto t=std::chrono::steady_clock::now();
            for(unsigned n=0;n<500000;++n){
                ctx.esp=512;
                X86_MEM32(520)=256+(changing?n:0);
                fn(ctx,base);
            }
            results[f][r]=std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-t).count()/500000;
        }
        for(auto& row:results) std::sort(row,row+7);
        printf("texture changing=%u host old %.2f new %.2f ns\n",changing,results[0][3],results[1][3]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-bind12-") as tmp:
    exe = Path(tmp) / "test.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-fno-strict-aliasing", "-Iwork/runtime", "-Iwork/generated",
                    "-x", "c++", "-", "-o", str(exe)], input=cpp.encode("ascii"), check=True)
    subprocess.run([exe], cwd=tmp, timeout=20, check=True)
