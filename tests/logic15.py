"""Compare the complete translated triangle functions on Windows."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import logic15 as m

root = Path("work/generated")
unit = (root / "x86_recomp.6.cpp").read_text("ascii")
raw = m.original(unit)
patch = m.overlay(raw, str.replace)
assert unit == (raw if "--raw" in sys.argv else patch)
assert m.overlay(patch, str.replace) == patch and m.original(patch) == raw
old = raw[raw.index(m.ENTRY):raw.index(m.END)]
new = patch.split(m.MID)[1].split(m.TAIL)[0]
for bad in (patch.replace(m.TAIL, ""), patch.replace("isfinite", "isnan", 1),
            raw.replace(old, old + "\n")):
    try:
        m.overlay(bad, str.replace)
    except ValueError:
        continue
    raise AssertionError("Accepted changed translation")

src = (root / "x86_recomp.0.cpp").read_text("ascii")
cross = src[src.index("X86_FUNC(__imp__sub_00012980)"):src.index("X86_WEAK_FUNC(sub_00012980,")]
cpp = r"""
#define NOMINMAX
#include "cpu/x86_ops.h"
#include <windows.h>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <random>
""" + cross + r"""
struct Snapshot { X86Context cpu; uint32_t stack[28]; unsigned calls; };
static Snapshot* trace;
X86_FUNC(sub_00012980) {
    if(trace){
        ++trace->calls;
        std::memcpy(&trace->cpu,&ctx,sizeof ctx);
        for(unsigned i=0;i<28;i++) trace->stack[i]=X86_MEM32(ctx.esp+i*4);
    }
    __imp__sub_00012980(ctx,base);
}
"""
cpp += old.replace("__imp__sub_00020E90", "before15")
cpp += new.replace("__imp__sub_00020E90", "after15")
cpp += r"""
constexpr unsigned pages[]={0x10000,0x18e000,0x18f000,0xd0050000,0x07fff000,
                            0x80000000,0x80010000,0x83fff000,0x0c000000};
static uint8_t* arena(){
    auto* p=(uint8_t*)VirtualAlloc(nullptr,1ull<<32,MEM_RESERVE,PAGE_NOACCESS);
    assert(p);
    for(auto off:pages) assert(VirtualAlloc(p+off,4096,MEM_COMMIT,PAGE_READWRITE));
    return p;
}
constexpr unsigned sp=0xd0050800, data=0x10100, out=0x10200;
static void setup(uint8_t* base,unsigned s,unsigned v,unsigned dst,float x,float y,float z,float dz){
    X86_MEMF32(0x18ed28)=0; X86_MEMF32(0x18ed2c)=X86_MEMF32(0x18f8fc)=1;
    X86_MEMF32(0x18ed30)=1.e-6f;
    float in[]={x,y,z,1,0,0,dz,0,0,0,0,1,1,0,0,1,0,1,0,1};
    for(unsigned i=0;i<20;i++) X86_MEMF32(v+i*4)=in[i];
    for(unsigned i=0;i<5;i++) X86_MEM32(s+4+i*4)=v+i*16;
    X86_MEM32(s+24)=dst;
}
int main(){
    SetErrorMode(SEM_FAILCRITICALERRORS|SEM_NOGPFAULTERRORBOX);
    auto* a=arena(); auto* b=arena(); uint8_t* base=a;
    std::mt19937 rng(15);
    unsigned cases=0, calls=0, hits=0, late=0;
    auto check=[&](unsigned s){
        for(auto p:pages) std::memcpy(b+p,a+p,4096);
        X86Context c{},d{};
        c.esp=s; c.esi=rng(); c.edx=rng(); c.ebx=rng(); c.top=cases%8;
        c.fcw=(cases&8)?127:895; c.fsw=rng(); c.cf=c.zf=c.pf=cases&1;
        for(auto& f:c.st) f=rng();
        std::memcpy(&d,&c,sizeof c);
        Snapshot u{},v{};
        trace=&u; before15(c,a); trace=&v; after15(d,b); trace=nullptr;
        if(std::memcmp(&c,&d,sizeof c)||std::memcmp(&u,&v,sizeof u)){
            std::fprintf(stderr,"context or callback mismatch %u\n",cases);
            std::abort();
        }
        for(auto p:pages) assert(!std::memcmp(a+p,b+p,4096));
        calls+=u.calls; hits+=c.eax&1; ++cases;
    };
    for(float dz:{1.f,-1.f,0.f,-0.f,-1.e-6f,std::nextafter(-1.e-6f,0.f),
                  std::nextafter(-1.e-6f,-1.f),NAN,INFINITY})
        for(float x:{-1.f,-0.f,0.f,.25f,1.f,1.00000012f,NAN})
            for(float y:{-.25f,0.f,.25f,.75f,1.f}) for(float z:{-1.f,-0.f,.5f,1.f,2.f}){
                setup(a,sp,data,out,x,y,z,dz);
                X86_MEM32(out)=0xdeadbeef;
                check(sp);
                if(dz==-1 && x==.25f && y==.25f && z==2){
                    assert(X86_MEMF32(out)==2); ++late;
                }
            }
    for(unsigned i=0;i<1024;i++){
        float x=std::nextafter(.25f,(i&16)?0.f:1.f);
        setup(a,sp,data,out,x,.75f,(i&32)?1.f:-.5f,-1);
        if(i&64) X86_MEM32(data+4*(i%19))=0x7fa00000u+i;
        if(i&128) X86_MEM32(data+4*((i+7)%19))=0xffc01234;
        if(i&256) X86_MEM32(0x18f8fc)=0x7fc00000;
        if(i&512) X86_MEM32(0x18ed28)=0xffc01234;
        check(sp);
    }
    for(unsigned i=0;i<18000;i++){
        unsigned s=sp,v=data,dst=out;
        switch(i%10){
        case 1:s=0x08000020;break;
        case 2:v=0x07ffffec;break;
        case 3:v=0x0bffffe8;break;
        case 4:s=0xf0010800;v=0x080107a0;break;
        case 5:dst=sp-68;break;
        case 6:dst=data+16;break;
        case 7:v=0xf0010100;dst=0x08010110;break;
        case 8:v=data+1;dst=out+1;break;
        case 9:dst=0x18ed2c;break;
        }
        setup(a,s,v,dst,.25f,.25f,.5f,-1);
        if(i%3==1) for(unsigned j=0;j<20;j++) X86_MEM32(v+j*4)=rng();
        if(i%3==2) for(unsigned j=0;j<20;j++) X86_MEMF32(v+j*4)=int(rng()%2049-1024)/256.f;
        check(s);
    }
    assert(late && hits && hits<calls && calls<cases);
    std::printf("PASS %u cases %u callbacks %u hits %u late proofs\n",cases,calls,hits,late);
    for(unsigned cw:{127u,895u}) for(int mode=0;mode<4;mode++){
        setup(a,sp,data,out,mode==1?2.f:.25f,.25f,.5f,mode==0?1.f:-1.f);
        double t[2][7];
        for(int r=0;r<7;r++)for(int j=0;j<2;j++){
            int k=(r+j)&1; X86Context c{}; c.fcw=cw;
            X86Func* fn=k?after15:before15;
            constexpr int n=250000;
            auto start=std::chrono::steady_clock::now();
            for(int i=0;i<n;i++){
                c.esp=sp; X86_MEM32(sp+12)=data+32; X86_MEM32(sp+16)=data+48;
                if(mode==3){
                    X86_MEMF32(data)=i%8==0?.25f:2.f;
                    X86_MEMF32(data+24)=i%2?1.f:-1.f;
                }
                fn(c,a);
            }
            t[k][r]=std::chrono::duration<double,std::nano>(
                std::chrono::steady_clock::now()-start).count()/n;
        }
        for(auto& row:t) std::sort(row,row+7);
        std::printf("cw %u path %d old %.2f new %.2f ns\n",cw,mode,t[0][3],t[1][3]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-logic15-") as tmp:
    exe = Path(tmp) / "check.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-fno-strict-aliasing", "-ffp-contract=off",
                    "-Iwork/runtime", "-x", "c++", "-", "-o", exe], check=True,
                   input=cpp.encode("ascii"))
    subprocess.run([exe], check=True, timeout=50)
