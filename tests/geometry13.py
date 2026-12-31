"""Compare actual 4928 sphere paths, including the point fallback and stack."""
from pathlib import Path
import os
import sys
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, str(Path("tools").resolve()))
import geometry13 as g
import traverse11

unit = Path("work/generated/x86_recomp.17.cpp").read_text("ascii")
raw = g.original(unit)
assert raw != unit and g.overlay(raw, str.replace) == g.overlay(unit, str.replace) == unit
assert traverse11.overlay(unit, str.replace) == unit
for bad in (unit.replace(g.TAIL, "", 1), unit.replace("frame + 28", "frame + 24", 1),
            raw.replace("0003C2D9 ", "0003C2DA ", 1)):
    assert bad not in (raw, unit)
    try:
        g.overlay(bad, str.replace)
    except ValueError:
        continue
    raise AssertionError("Unexpected geometry accepted")

u = Path("work/generated/x86_recomp.92.cpp").read_text("ascii")
point = u[u.index("X86_FUNC(__imp__sub_0012628D)"):u.index("X86_WEAK_FUNC(sub_0012628D,")]
hook = Path("tools/point04.inc").read_text("ascii")
assert Path("work/src/hooks.cpp").read_text("ascii").endswith(hook)
cpp = r"""
#include "cpu/x86_ops.h"
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <vector>
""" + point + hook
for name, text in (("old13", raw), ("new13", unit)):
    cpp += g.body(text).replace("__imp__sub_0003C290", name)

cpp += r"""
static uint32_t seed=71;
static uint32_t bits(){
    seed^=seed<<13; seed^=seed>>17; return seed^=seed<<5;
}
constexpr unsigned edge=1u<<26, mat=0x25bae8;
static std::vector<uint8_t> a(edge+4096),b(a.size());
static void check(unsigned i){
    auto* base=a.data();
    X86Context c{},d{};
    c.eax=bits();c.ebx=bits();c.ecx=bits();c.edx=bits();
    c.esi=bits();c.edi=bits();c.ebp=bits();c.fsw=bits();
    c.cf=bits()&1;c.sf=bits()&1;c.of=bits()&1;c.pf=bits()&1;c.zf=bits()&1;
    c.fcw=127+256*((i>>3)&3); c.top=i&7;
    for(auto& v:c.st)v=double(int32_t(bits()));
    unsigned mode=(i>>5)&15;
    c.esp=2048;
    if(mode==1)c.esp=edge+4*(bits()%14);
    if(mode==2)c.esp=mat+44;
    if(mode==3)c.esp=0x2699f8;
    uint32_t src=64+(bits()&3);
    if(mode==4)src=edge-4*(1+bits()%3);
    if(mode==5)src=c.esp-16;
    if(mode==6)src=c.esp-44+4*(bits()%4);
    if(mode==7)src=mat;
    auto value=[&](){
        if(mode==8)return bits();
        if(mode==9)return uint32_t(0x7fc00123);
        float v=mode==10?0.f:float(int32_t(bits()))/134217728.f;
        uint32_t u;std::memcpy(&u,&v,4);return u;
    };
    for(unsigned k=0;k<16;k++) {
        X86_MEM32(mat+4*k)=value();
        X86_MEM32(320+4*k)=value();
    }
    for(unsigned k=0;k<3;k++)X86_MEM32(src+4*k)=value();
    X86_MEM32(0x2699e8)=i&512?320:0;
    X86_MEM32(0x2699f0)=bits();
    X86_MEM32(0x25bb80)=value();
    for(unsigned j=0;j<4;j++)X86_MEM32(0x25bc54+4*j)=value();
    X86_MEM32(c.esp+4)=src;
    X86_MEM32(c.esp+8)=value();
    std::memcpy(&d,&c,sizeof(c));
    for(unsigned off:{0u,0x25ba00u,0x269800u,edge-256})
        std::memcpy(b.data()+off,base+off,2304);
    old13(c,base);new13(d,b.data());
    bool same=!std::memcmp(&c,&d,sizeof(c));
    for(unsigned off:{0u,0x25ba00u,0x269800u,edge-256})
        same &= !std::memcmp(b.data()+off,base+off,2304);
    if(!same){std::fprintf(stderr,"FAIL case %u mode %u\n",i,mode);std::exit(71);}
}
int main(){
    for(unsigned i=0;i<16384;i++)check(i);
    std::puts("PASS 16384 sphere CPU and memory comparisons");
    auto* base=a.data();
    for(unsigned k=0;k<16;k++)X86_MEMF32(mat+k*4)=float(k%5==0);
    X86_MEMF32(0x25bb80)=1;
    for(unsigned j=0;j<4;j++)X86_MEMF32(0x25bc54+4*j)=1;
    X86_MEMF32(64)=1;X86_MEMF32(68)=0;
    X86_MEM32(2052)=64;X86_MEMF32(2056)=2;
    for(unsigned extra:{0u,mat}){
        X86_MEM32(0x2699e8)=extra;
        double t[2][7];
        for(int r=0;r<7;r++)for(int j=0;j<2;j++){
            int k=(j+r)&1;
            X86Context c{};c.fcw=895;
            auto fn=k?new13:old13;
            constexpr int n=250000;
            auto start=std::chrono::steady_clock::now();
            for(int i=0;i<n;i++){
                c.esp=2048;X86_MEMF32(72)=float((i&7)-5);
                fn(c,base);
            }
            t[k][r]=std::chrono::duration<double,std::nano>(
                std::chrono::steady_clock::now()-start).count()/n;
        }
        for(auto& v:t)std::sort(v,v+7);
        std::printf("%u transform(s) old/new %.2f/%.2f ns\n",1+!!extra,t[0][3],t[1][3]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="geometry13-") as tmp:
    exe = Path(tmp) / "probe.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-fno-strict-aliasing", "-ffp-contract=off",
                    "-Iwork/runtime", "-Iwork/generated", "-x", "c++", "-", "-o", exe],
                   input=cpp.encode("ascii"), check=True)
    subprocess.run([exe], check=True, timeout=30)
