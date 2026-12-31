"""Compare prepared material and draw paths using actual translated guest functions."""
from pathlib import Path
import os
import sys
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, str(Path("tools").resolve()))
import geometry12 as g
import stack10

unit = Path("work/generated/x86_recomp.14.cpp").read_text("ascii")
raw = g.original(unit)
assert raw != unit and g.overlay(raw, str.replace) == g.overlay(unit, str.replace) == unit
assert stack10.overlay(14, unit) == unit
for bad in (unit.replace(g.END, "", 1), raw.replace("loc_00037724:", "bad:", 1),
            unit.replace("g_eax", "g_esp", 1)):
    assert bad not in (raw, unit)
    try:
        g.overlay(bad, str.replace)
    except ValueError:
        continue
    raise AssertionError("Accepted changed translation")

cpp = r"""
// This isolated harness replaces individual XDK calls with tracing stubs.
#define THPS_REFERENCE_PAIR17
#include "stack10.h"
#include <windows.h>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <vector>
[[noreturn]] void x86_trap(X86Context&,uint32_t,const char*) {std::abort();}
static bool trace=true;
static std::vector<uint32_t> calls;
static uint32_t dest;
[[gnu::noinline]] static void stub(X86Context& c,uint8_t* base,uint32_t pc,unsigned pop){
    if(trace){
        calls.push_back(pc);
        for(auto v:{c.eax,c.ebx,c.ecx,c.edx,c.esi,c.edi,c.ebp,c.esp,c.cf,c.pf,c.of,c.sf,c.zf})
            calls.push_back(v);
        for(unsigned j=0;j<4;j++)calls.push_back(X86_MEM32(c.esp+4*j));
        for(unsigned j=0;j<16;j++)calls.push_back(X86_MEM32(0x25bcc8+4*j));
    }
    c.esp+=pop;
    c.eax=pc==0x1180e0?dest:pc;
    c.ecx=pc^0x3355; c.edx=pc^0x5577;
}
"""
for addr in (0x3B2C0,0x3B640,0x36BE0,0x36CE0,0x3B280,0x118260,0x114E30,
             0x1180E0,0x3B5C0,0x3B5F0,0x114570,0x117B90,0x1141B0):
    pop = 16 if addr in (0x117B90,0x1141B0) else 12 if addr in (0x1180E0,0x118260,0x114E30) else 4
    cpp += f"X86_FUNC(sub_{addr:08X}) {{stub(ctx,base,{addr},{pop});}}\n"
for name, text in (("old", raw), ("fast", unit)):
    for pc in ("376F0","378BA","377B5","37790","36E70"):
        part = g.body(text, pc).replace("__imp__sub_000"+pc, name+pc)
        for target in ("376F0","377B5","378BA"):
            part = part.replace("sub_000"+target+"(", name+target+"(")
        cpp += part

cpp += r"""
constexpr unsigned len=0x300000;
static uint8_t* alloc(){
    auto* p=(uint8_t*)VirtualAlloc(nullptr,1ull<<32,MEM_RESERVE,PAGE_NOACCESS);
    assert(p);
    for(unsigned off:{0u,0x80000000u,0x07fff000u,0x08000000u})
        assert(VirtualAlloc(p+off,(off>>24==7||off>>24==8)?4096:len,MEM_COMMIT,PAGE_READWRITE));
    return p;
}
static void setup(uint8_t* base,unsigned obj,unsigned mat,unsigned mode,unsigned n,unsigned layers){
    X86_MEM32(mat+4)=layers;
    X86_MEM32(0x25bd10)=mode&8?2:0;
    for(unsigned i=0;i<4;i++){
        X86_MEM32(mat+24+i*4)=(mode+i)&0x89;
        X86_MEM32(mat+40+i*4)=(mode&16)&&!(i&1)?0:0x7000;
        X86_MEM32(mat+168+i*4)=0x8000;
        for(unsigned k=0;k<3;k++)X86_MEM32(mat+56+12*i+4*k)=mode*31+i*3+k;
    }
    X86_MEM32(mat+216)=0x5000;
    X86_MEM8(obj)=4;
    X86_MEM16(obj+6)=24; X86_MEM16(obj+8)=n;
    X86_MEM16(obj+10)=mode&1?0:12;
    X86_MEM16(obj+12)=mode&2?3:1;
    X86_MEM16(obj+14)=0;
    X86_MEM32(obj+24)=mode;
    X86_MEM32(obj+40)=mat;
    X86_MEM32(obj+132)=mode&32?0:0x6000;
    for(unsigned i=0;i<3;i++)X86_MEM32(obj+120+i*4)=0x1234+i;
    for(unsigned i=0;i<256;i++){
        X86_MEM32(0x4dfc+i*4)=0x88770000+i;
        X86_MEM8(0x6000+i)=uint8_t(i*79);
    }
}
int main(){
    auto* a=alloc();auto* b=alloc();
    unsigned count=0;
    for(unsigned i=0;i<192;++i){
        unsigned obj=i%3?0x1000:0x08001000;
        unsigned mat=i%6?0x2000:0x07ffffc0;
        dest=i%13?(i%7?0x9000:0xf0009000):0x5ffc;
        setup(a,obj,mat,i*13,i%129,i%5);
        for(unsigned off:{0u,0x80000000u,0x07fff000u,0x08000000u})
            std::memcpy(b+off,a+off,(off>>24==7||off>>24==8)?4096:len);
        for(int draw:{0,1}){
            X86Context c{},d{};
            c.ecx=draw?obj:mat;
            c.esp=(i%4||!(i%6))?0x100000:0x08000000+4*(i%27);
            c.esi=0x77;c.edi=0x44;c.ebx=0x8877;c.ebp=0x55;
            c.cf=c.pf=i&1;c.of=c.sf=i&2?1:0;c.fcw=i&4?127:895;
            c.top=i%8;
            std::memcpy(&d,&c,sizeof(c));
            calls.clear();(draw?old37790:old36E70)(c,a);auto expected=calls;
            calls.clear();(draw?fast37790:fast36E70)(d,b);
            assert(calls==expected && !std::memcmp(&c,&d,sizeof(c)));
            for(unsigned off:{0u,0x80000000u,0x07fff000u,0x08000000u})
                assert(!std::memcmp(a+off,b+off,(off>>24==7||off>>24==8)?4096:len));
            ++count;
        }
    }
    std::printf("PASS %u full state, calls and memory comparisons\n",count);
    trace=false;
    dest=0x9000;
    for(int n:{-1,-2,0,1,16,64,128}){
        setup(a,0x1000,0x2000,n==-2?16:n==0?32:4,n<1?0:n,4);
        double t[2][7];
        for(int r=0;r<7;r++)for(int j=0;j<2;j++){
            int k=(r+j)&1;
            auto fn=n<0?(k?fast36E70:old36E70):(k?fast37790:old37790);
            X86Context c{}; c.fcw=895;
            constexpr int reps=50000;
            auto begin=std::chrono::steady_clock::now();
            for(int i=0;i<reps;++i){
                c.esp=0x100000;c.ecx=n<0?0x2000:0x1000;
                fn(c,a);
            }
            t[k][r]=std::chrono::duration<double,std::nano>(
                std::chrono::steady_clock::now()-begin).count()/reps;
        }
        for(auto& row:t)std::sort(row,row+7);
        std::printf("%d old %.2f new %.2f ns\n",n,t[0][3],t[1][3]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="geometry12-") as tmp:
    exe = Path(tmp) / "probe.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-ffp-contract=off", "-fno-strict-aliasing",
                    "-Iwork/runtime", "-Iwork/generated", "-x", "c++", "-", "-o", exe],
                   input=cpp.encode("ascii"), check=True)
    subprocess.run([exe], check=True, timeout=30)
