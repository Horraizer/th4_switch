"""Compare the generated key scans on Windows. Run in the checkout root."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import logic14 as m

unit = Path("work/generated/x86_recomp.25.cpp").read_text("ascii")
raw = m.original(unit)
patched = m.overlay(raw, str.replace)
assert patched == m.overlay(patched, str.replace) and m.original(patched) == raw
assert unit == (raw if "--raw" in sys.argv else patched)
for bad in [patched.replace(m.TAIL, ""), patched.replace("next14", "oops", 1)] + [
        raw.replace(m.body(raw, a), m.body(raw, a) + "\n") for a in m.PINS]:
    try:
        m.overlay(bad, str.replace)
    except ValueError:
        continue
    raise AssertionError("Accepted changed translation")

fast = patched.split(m.MID)[1].replace(m.TAIL, "")
cpp = r"""
#define NOMINMAX
#include "cpu/x86_ops.h"
#include <windows.h>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
static unsigned reused, fallback;
"""
for a in "525D0 526F0 52850 528E0 52A60 52B20 52B90 52CB0".split():
    cpp += m.body(raw, a).replace("__imp__sub_", "sub_").replace(
        f"X86_FUNC(sub_{a})", f'extern "C" __attribute__((noinline)) void sub_{a}'
        '(X86Context& __restrict ctx, uint8_t* base)')
for label, text in [("old14", raw), ("new14", fast)]:
    scan = m.body(text, "53620").replace("__imp__sub_00053620", label)
    cpp += scan
    alt = m.body(text, "53678").replace("__imp__sub_00053678", label + "alt")
    prologue = scan[:scan.index("loc_00053672:")].replace(label, label + "entry")
    prologue = prologue.replace("goto loc_00053680;", "return " + label + "alt(ctx, base);")
    cpp += alt + prologue + scan[scan.index("loc_000538BE:"):]
cpp += m.body(fast, "53620").replace("__imp__sub_00053620", "checked14").replace(
    "std::memcpy(base + s", "++reused; std::memcpy(base + s").replace(
    "            sub_000525D0(", "            ++fallback; sub_000525D0(")
cpp += r"""
struct Region { uint32_t start, size; };
constexpr Region regions[]={{0,0x280000},{0x07fff000,4096},{0x80000000,0x20000},
                            {0xd0050000,0x10000}};
static uint8_t* arena(){
    auto* p=(uint8_t*)VirtualAlloc(nullptr,1ull<<32,MEM_RESERVE,PAGE_NOACCESS);
    assert(p);
    for(auto r:regions) assert(VirtualAlloc(p+r.start,r.size,MEM_COMMIT,PAGE_READWRITE));
    return p;
}
constexpr unsigned obj=0x1000, sp0=0xd0058084, q0=0x10001;
static void init(uint8_t* base,unsigned sp,unsigned q,unsigned mode,
                 unsigned count,unsigned keys,float time){
    X86_MEMF32(0x18ed28)=0; X86_MEMF32(0x18ed2c)=X86_MEMF32(0x18fbe4)=1;
    X86_MEMF32(0x1912e4)=1.f/32768; X86_MEMF32(0x1912e8)=1.f/32;
    for(unsigned i=0;i<4096;i++) X86_MEM8(0x273478+i)=i*57;
    X86_MEM32(obj+4)=0x800000; X86_MEM32(obj+8)=count;
    X86_MEM32(obj+16)=q; X86_MEM32(obj+20)=0x30000;
    X86_MEM32(obj+44)=0x3000; X86_MEM32(obj+48)=0x4000;
    for(unsigned j=0;j<count;j++){
        unsigned start=q;
        for(unsigned k=0;k<keys;k++){
            unsigned f=mode==32 ? (j*3+k)%16 : mode;
            unsigned h=(f<<11)|((mode==33?k/2:k)*2);
            X86_MEM8(q)=h; ++q; X86_MEM8(q)=h>>8; ++q;
            unsigned n=(f&7)?6-__builtin_popcount(f&7):((f&8)?1:6);
            for(unsigned i=0;i<n;i++){X86_MEM8(q)=j+7*k+11*i; ++q;}
        }
        X86_MEM16(0x3000+2*j)=q-start;
        X86_MEM16(0x4000+2*j)=2;
        X86_MEM16(0x30000+2*j)=0x00c0u+(j<<8);
    }
    X86_MEM32(sp+4)=0x40000; X86_MEM32(sp+8)=0x50000; X86_MEMF32(sp+12)=time;
}
static void run(X86Func* fn,X86Context& c,uint8_t* base,unsigned sp){
    c.ecx=obj; c.esp=sp; X86_MEM32(sp+4)=0x40000; X86_MEM32(sp+8)=0x50000;
    fn(c,base);
}
int main(){
    auto* a=arena(); auto* b=arena(); unsigned cases=0;
    auto check=[&](unsigned sp,unsigned q,unsigned mode,unsigned count,
                   unsigned keys,float time,bool alt=false,bool trace=true){
        init(a,sp,q,mode,count,keys,time);
        for(auto r:regions) std::memcpy(b+r.start,a+r.start,r.size);
        X86Context c{},d{};
        c.fcw=cases&2?127:895; c.top=(cases/2)%8; c.fsw=cases*13;
        c.ebx=~cases; c.esi=cases*137; c.edi=0x12345678; c.ebp=0x11223344;
        c.pf=c.zf=1; c.cf=c.of=cases&1;
        std::memcpy(&d,&c,sizeof c);
        run(alt?old14entry:old14,c,a,sp);
        run(alt?new14entry:(trace?checked14:new14),d,b,sp);
        assert(!std::memcmp(&c,&d,sizeof c));
        for(auto r:regions) assert(!std::memcmp(a+r.start,b+r.start,r.size));
        ++cases;
    };
    for(unsigned m=0;m<=33;++m)for(float t:{-1.f,0.f,1.f,2.f,5.25f,13.f,99.f,NAN}){
        check(sp0,q0,m,4,8,t);
        check(sp0,0xf0002001,m,2,6,t,true);
        check(sp0,0x80002001,m,4,8,t,false,false);
    }
    check(sp0,q0,0,0,1,0);
    check(sp0,q0,0,1,1,0);
    check(sp0,0x08002001u,32,2,8,99);
    check(sp0,0xf0002001u,32,2,8,99);
    assert(reused && !fallback);
    for(auto pair:{Region{0x80010084u,0x08010068u},Region{0xf0010084u,0x80010068u},
                   Region{sp0,sp0-28u},Region{0x2734d4u,q0},Region{sp0,0x07fffff4u},
                   Region{0x08000044u,q0}}){
        auto prev=fallback;
        check(pair.start,pair.size,pair.start==0x2734d4u?8:0,1,2,99);
        assert(fallback>prev);
    }
    std::printf("PASS %u scans, %u reuses, %u guarded calls\n",cases,reused,fallback);
    for(unsigned keys:{1u,2u,5u,12u}){
        constexpr unsigned n=48, reps=2600;
        init(a,sp0,q0,32,n,keys,keys==5?7.25f:99.f);
        double times[2][7];
        for(int r=0;r<7;r++)for(int j=0;j<2;j++){
            int k=(r+j)&1;
            X86Context c{}; c.fcw=895;
            auto start=std::chrono::steady_clock::now();
            for(unsigned i=0;i<reps;i++) run(k?new14:old14,c,a,sp0);
            times[k][r]=std::chrono::duration<double,std::nano>(
                std::chrono::steady_clock::now()-start).count()/(n*reps);
        }
        for(auto& t:times) std::sort(t,t+7);
        std::printf("%u keys old %.2f new %.2f ns/track\n",keys,times[0][3],times[1][3]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-logic14-") as tmp:
    exe = Path(tmp) / "compare.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-fno-strict-aliasing", "-ffp-contract=off",
                    "-Iwork/runtime", "-x", "c++", "-", "-o", exe], input=cpp.encode("ascii"),
                   check=True)
    subprocess.run([exe], check=True, timeout=45)
