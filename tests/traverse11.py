"""Differential test of the prepared 4928 traversal, including call frames."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, str(Path("tools").resolve()))
import traverse11 as tr

root = Path("work/generated")
unit = (root / "x86_recomp.17.cpp").read_text("ascii")
raw = tr.original(unit)
assert raw != unit and tr.overlay(raw, str.replace) == tr.overlay(unit, str.replace) == unit
old = raw[raw.index(tr.ENTRY):raw.index(tr.END)]
new = unit.split(tr.MID)[1].split(tr.TAIL)[0]
assert new.count("auto push11") == 4
for bad in (raw.replace(old, old.replace("ctx.esi", "ctx.esp", 1)),
            unit.replace(tr.TAIL, ""), unit.replace("push11(", "foo(", 1)):
    assert bad not in (unit, raw)
    try:
        tr.overlay(bad, str.replace)
    except ValueError:
        continue
    raise AssertionError("Accepted changed traversal")


def function(number, address):
    s = (root / f"x86_recomp.{number}.cpp").read_text("ascii")
    i = s.index(f"X86_FUNC(__imp__sub_{address})")
    return s[i:s.index(f"X86_WEAK_FUNC(sub_{address},", i)]


cpp = r"""
#include "cpu/x86_ops.h"
#include <windows.h>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <vector>
""" + function(92, "0012628D") + Path("tools/point04.inc").read_text("ascii")
cpp += function(17, "0003C290") + r"""
static bool trace=true;
static unsigned hits[8];
static std::vector<uint32_t> log11;
static void mark(X86Context& c,uint8_t* base,int n) {
    if (!trace) return;
    unsigned j=0;
    for(unsigned pc:{0x3cfa0u,0x3cfbau,0x3d1bbu,0x3d1d5u,0x3d263u,0x3d27du,0x3d35fu,0x3d379u}){
        if(X86_MEM32(c.esp)==pc) ++hits[j];
        ++j;
    }
    for (auto v:{c.eax,c.ebx,c.ecx,c.edx,c.esi,c.edi,c.esp,c.ebp}) log11.push_back(v);
    for (int i=0;i<n;++i) log11.push_back(X86_MEM32(c.esp+i*4));
}
static uint32_t dynamic20=0;
X86_FUNC(sub_0003C290) {
    mark(ctx,base,3);
    if (trace && dynamic20 && ctx.esi==0x8100)
        X86_MEM32(dynamic20+16)=X86_MEM32(dynamic20+20);
    __imp__sub_0003C290(ctx,base);
}
X86_FUNC(sub_0003A350) {
    mark(ctx,base,4);
    ctx.eax=(ctx.esi>>8)&1;
    ctx.esp+=4;
}
X86_FUNC(sub_0003C560) {mark(ctx,base,2);x87_push(ctx,ctx.esi);ctx.esp+=4;}
"""
for pc in ("00036E70", "00037790", "00114570", "0010DBF0", "0003C970"):
    cpp += "X86_FUNC(sub_" + pc + ") {mark(ctx,base,1);ctx.esp+=4;}\n"
cpp += old.replace("__imp__sub_0003CF20", "before11")
cpp += new.replace("__imp__sub_0003CF20", "after11")
cpp += r"""
constexpr uint32_t size11=0x300000, obj=0x2000, list=0x3000;
static void setup(uint8_t* base,unsigned n,unsigned m) {
    X86_MEM32(obj)=m&1?256:0;
    X86_MEM32(obj+0x1c)=X86_MEM32(obj+0x28)=list;
    X86_MEM32(obj+0x20)=X86_MEM32(obj+0x2c)=n;
    X86_MEM32(obj+0x34)=n/3;X86_MEM32(obj+0x38)=n/3;
    X86_MEM32(0x2699e8)=m&2?0x25bae8:0;
    for(unsigned i=0;i<4;++i) {
        X86_MEMF32(0x25bae8+i*20)=1;
        X86_MEMF32(0x25bc54+4*i)=1;
    }
    X86_MEMF32(0x25bb80)=1;
    for(unsigned i=0;i<n;++i){
        uint32_t p=0x8000+256*i;
        X86_MEM32(list+4*i)=p;
        X86_MEM8(p+16)=!(m&4) || i%7!=0;
        X86_MEM32(p+28)=(m&4)&&i%5==0?0:~0u;
        X86_MEM32(p+40)=i/4+1;
        X86_MEMF32(p+0x6c)=(m&8)&&i%3==0?6.f:-5.f;
        X86_MEMF32(p+0x70)=2.f;
    }
}
static void args(uint8_t* base,uint32_t sp,unsigned flags,unsigned mask) {
    X86_MEM32(sp+4)=obj;X86_MEM32(sp+8)=flags;X86_MEM32(sp+12)=mask;
}
int main(){
    auto alloc=[]{
        auto* p=(uint8_t*)VirtualAlloc(nullptr,1ull<<32,MEM_RESERVE,PAGE_NOACCESS);
        assert(p && VirtualAlloc(p,size11,MEM_COMMIT,PAGE_READWRITE));
        return p;
    };
    auto* a=alloc();auto* b=alloc();
    unsigned cases=0;
    for(auto* p:{a,b})for(auto addr:{0x08010000u,0xf0010000u,0x80010000u,0x07fff000u,0x80000000u,0x08000000u})
        assert(VirtualAlloc(p+addr,4096,MEM_COMMIT,PAGE_READWRITE));
    for(uint32_t edge:{0x100000u,0xd0100000u,0xd8000000u,0x80000000u,0x08000000u,0x0c000000u,0xf0000000u,0xf4000000u,0u}){
        uint32_t l=thps_va(edge-4096),h=thps_va(edge);
        for(auto* p:{a,b})for(auto at:{l,h})assert(VirtualAlloc(p+at,4096,MEM_COMMIT,PAGE_READWRITE));
        for(unsigned i=0;i<128;++i){
            X86Context c{},d{};
            c.esp=edge+4*((i>>5)+9);
            c.fcw=(i&32)?127:895;c.top=i%8;
            c.ebx=i*73;c.ebp=~i;c.esi=9;c.edi=31;c.eax=i*311;c.edx=1;
            std::memcpy(&d,&c,sizeof(c));
            setup(a,24,i>>2);
            uint8_t* base=a;
            if(i&64){
                auto original=X86_MEM32(list+4);
                uint32_t alias=(i&32)?0xf0010000u:0x08010000u;
                if(edge==0x100000u && (i&16)){
                    alias=0x07ffffa0u;
                    std::memcpy(a+alias,a+original,96);
                    std::memcpy(a+thps_va(alias+96),a+original+96,32);
                    for(auto at:{0x07fff000u,0x80000000u})std::memcpy(b+at,a+at,4096);
                } else std::memcpy(a+thps_va(alias),a+original,128);
                X86_MEM32(list+4)=alias;
            }
            std::memcpy(b+0x80010000u,a+0x80010000u,4096);
            args(a,c.esp,i&31,i*37);
            std::memcpy(b,a,size11);
            for(auto at:{l,h})std::memcpy(b+at,a+at,4096);
            log11.clear();before11(c,a);auto expected=log11;
            log11.clear();after11(d,b);
            assert(log11==expected && !std::memcmp(&c,&d,sizeof(c)));
            assert(!std::memcmp(a,b,size11));
            assert(!std::memcmp(a+0x80010000u,b+0x80010000u,4096));
            for(auto at:{l,h})assert(!std::memcmp(a+at,b+at,4096));
            if(edge==0x100000u && (i&80)==80)
                for(auto at:{0x07fff000u,0x80000000u})assert(!std::memcmp(a+at,b+at,4096));
            ++cases;
        }
    }
    // Guard the end of a real pointer list with an inaccessible page.
    // The callback alters a prefetched pointer before iteration four.
    constexpr uint32_t guard = 0x510000u;
    for (auto* p : {a,b})
        assert(VirtualAlloc(p+guard-8192,8192,MEM_COMMIT,PAGE_READWRITE));
    for (unsigned n : {511u,512u,513u,1023u,1024u,1537u,1820u}) {
        for (unsigned mode : {1u,2u,3u,5u,9u}) {
            X86Context c{},d{};
            c.esp=0x100000; c.fcw=575; c.top=n%8;
            std::memcpy(&d,&c,sizeof(c));
            auto* base=a;
            setup(base,n,0);
            args(base,c.esp,mode,0);
            dynamic20=guard-n*4;
            std::memcpy(a+dynamic20,a+list,n*4);
            X86_MEM32(obj+0x1c)=X86_MEM32(obj+0x28)=dynamic20;
            std::memcpy(b,a,size11);
            std::memcpy(b+dynamic20,a+dynamic20,n*4);
            log11.clear();before11(c,a);auto expected=log11;
            log11.clear();after11(d,b);
            assert(expected==log11 && !std::memcmp(&c,&d,sizeof(c)));
            assert(!std::memcmp(a,b,size11) && !std::memcmp(a+dynamic20,b+dynamic20,n*4));
            if (mode==1) assert(X86_MEM32(dynamic20+16)==X86_MEM32(dynamic20+20));
            ++cases;
        }
    }
    dynamic20=0;
    std::printf("PASS %u traversal cases\n",cases);
    for(auto n:hits) assert(n);
    trace=false;
    constexpr int N=384, reps=1000;
    for(unsigned mode:{1u,5u,7u,3u,9u}){
        setup(a,N,mode==3?12:0);
        double t[2][7];
        for(int r=0;r<7;++r)for(int j=0;j<2;++j){
            int k=(j+r)&1;
            X86Context c{};c.fcw=895;
            args(a,0xd0100000,mode,0);
            X86Func* fn=k?after11:before11;
            auto start=std::chrono::steady_clock::now();
            for(int i=0;i<reps;++i){c.esp=0xd0100000;fn(c,a);}
            t[k][r]=std::chrono::duration<double,std::nano>(
                std::chrono::steady_clock::now()-start).count()/(N*reps*((mode&3)==3?2:1));
        }
        for(auto& row:t)std::sort(row,row+7);
        std::printf("flags %u original %.2f direct %.2f ns/node\n",mode,t[0][3],t[1][3]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="traverse11-") as tmp:
    exe = Path(tmp) / "probe.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-fno-strict-aliasing", "-ffp-contract=off",
                    "-Iwork/runtime", "-Iwork/generated", "-x", "c++", "-", "-o", exe],
                   check=True, input=cpp.encode("ascii"))
    subprocess.run([exe], check=True, timeout=40)
