"""Exercise the actual projection and its eight-corner visibility caller."""
from pathlib import Path
import os
import sys
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import emit15 as g

unit = Path("work/generated/x86_recomp.92.cpp").read_text("ascii")
raw = g.original(unit)
assert raw != unit and g.overlay(raw, str.replace) == g.overlay(unit, str.replace) == unit
for bad in (unit.replace(g.TAIL, "", 1), unit.replace("out, 12);", "out, 16);", 1),
            raw.replace("001269B3 ", "001269B4 ", 1)):
    assert bad not in (raw, unit)
    try:
        g.overlay(bad, str.replace)
    except ValueError:
        continue
    raise AssertionError("Accepted changed projection")


def body(t, pc):
    i = t.index(f"X86_FUNC(__imp__sub_{pc})")
    return t[i:t.index(f"X86_WEAK_FUNC(sub_{pc},", i)]


cpp = r"""
#include "cpu/x86_ops.h"
#include <windows.h>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <vector>
static bool trace=true;
static std::vector<uint8_t> events;
static void record(X86Context& c,uint8_t* base){
    if(!trace)return;
    auto p=reinterpret_cast<const uint8_t*>(&c);
    events.insert(events.end(),p,p+sizeof(c));
    for(int j=0;j<16;j++)events.push_back(X86_MEM8(c.esp+j));
}
"""
for pc in ("00126260", "0012684F"):
    cpp += body(unit, pc)
    cpp += f"X86_FUNC(sub_{pc}) {{record(ctx,base);__imp__sub_{pc}(ctx,base);}}\n"
cpp += body(unit, "0012628D") + Path("tools/point04.inc").read_text("ascii")
caller = Path("work/generated/x86_recomp.17.cpp").read_text("ascii")
for name, src in (("old", raw), ("fast", unit)):
    cpp += g.body(src).replace(g.NAME, name + "15")
    cpp += body(caller, "0003C399").replace("__imp__sub_0003C399", name + "inner").replace(
        "sub_001269A6(", name + "15(")
    cpp += body(caller, "0003C390").replace("__imp__sub_0003C390", name + "box").replace(
        "sub_0003C399(", name + "inner(")

cpp += r"""
static uint32_t seed=811;
static uint32_t bits(){seed^=seed<<13;seed^=seed>>17;return seed^=seed<<5;}
constexpr unsigned edge=0x08000000u,view=0x25bae8,proj=0x25bb28;
static auto alloc(){
    auto* p=(uint8_t*)VirtualAlloc(nullptr,1ull<<32,MEM_RESERVE,PAGE_NOACCESS);
    assert(p && VirtualAlloc(p,0x300000,MEM_COMMIT,PAGE_READWRITE));
    for(auto off:{edge-4096,edge,0x80000000u})
        assert(VirtualAlloc(p+off,4096,MEM_COMMIT,PAGE_READWRITE));
    return p;
}
static void setup(uint8_t* base){
    X86_MEMF32(0x1a3608)=-0.00001f;
    X86_MEMF32(0x18ed30)=0.00001f;
    X86_MEMF32(0x18ed28)=0;
    X86_MEMF32(0x18ed2c)=-1;
    X86_MEMF32(0x18ed9c)=1;
    X86_MEMF32(0x25bb80)=1;
    X86_MEMF32(0x25bb84)=100;
    for(unsigned k=0;k<16;k++)
        X86_MEMF32(view+4*k)=X86_MEMF32(proj+4*k)=float(k%5==0);
    for(unsigned j=0;j<8;j++)X86_MEMF32(64+j*4)=float(j+4);
    X86_MEMF32(72)=-9;X86_MEMF32(88)=-3;
    X86_MEMF32(132)=2;X86_MEMF32(136)=-4;
    X86_MEM32(2056)=128;
    X86_MEM32(2060)=proj;
}
int main(){
    SetErrorMode(SEM_NOGPFAULTERRORBOX);
    auto* a=alloc();auto* b=alloc();auto* base=a;
    setup(a);setup(b);
    unsigned divided=0,skipped=0;
    for(unsigned i=0;i<16384;i++){
        X86Context c{},d{};
        c.fcw=127+256*((i>>3)&3);c.fsw=bits();c.top=i&7;
        c.eax=bits();c.ebp=bits();c.esi=bits();c.edi=bits();c.ecx=bits();
        c.cf=bits()&1;c.sf=bits()&1;c.pf=bits()&1;c.zf=bits()&1;c.of=bits()&1;
        for(double& v:c.st)v=int32_t(bits());
        unsigned mode=(i>>5)&15;
        bool box=i&512;
        c.esp=mode==1?edge+4*(bits()%4):2048;
        unsigned src=128+(bits()&3),mat=256+(bits()&3),dst=512+(bits()&3);
        switch(mode){
        case 2:src=edge-8;break;
        case 3:mat=edge-32;break;
        case 4:dst=edge-4;break;
        case 5:dst=src;break;
        case 6:dst=mat+3;break;
        case 7:dst=c.esp-12;break;
        case 8:src=c.esp-8;break;
        case 9:mat=c.esp-48;break;
        case 10:src=0xf0000100u;dst=edge+256;break;
        case 11:dst=c.esp+8;break;
        }
        auto value=[&](){
            if(mode==12)return bits();
            if(mode==13)return 0x7fc01234u;
            float x=mode==14?0.f:float(int32_t(bits()))/134217728.f;
            unsigned v;std::memcpy(&v,&x,4);return v;
        };
        for(int j=0;j<16;j++)X86_MEM32(mat+4*j)=value();
        for(int j=0;j<3;j++)X86_MEM32(src+4*j)=value();
        if(mode==15){
            for(int j=0;j<16;j++)X86_MEMF32(mat+4*j)=float(j%5==0);
        }
        if(box){
            X86_MEM32(0x2699e8)=i&1024?view:0;
            for(int j=0;j<8;j++)X86_MEM32(64+4*j)=value();
            X86_MEMF32(proj+60)=i&2048?2.f:1.f;
        }
        X86_MEM32(c.esp+4)=box?64:dst;
        X86_MEM32(c.esp+8)=src;X86_MEM32(c.esp+12)=mat;
        std::memcpy(&d,&c,sizeof(c));
        auto sync=[&](bool check){
            bool ok=true;
            for(auto off:{0u,edge-4096,0x80000000u,0x25b000u,0x269000u}){
                if(check)ok &= !std::memcmp(a+off,b+off,4096);
                else std::memcpy(b+off,a+off,4096);
            }
            return ok;
        };
        sync(false);events.clear();(box?oldbox:old15)(c,a);
        auto expected=events;
        if(!box){
            if(events.size()==sizeof(c)+16)++skipped;else ++divided;
        }
        events.clear();(box?fastbox:fast15)(d,b);
        if(events!=expected||std::memcmp(&c,&d,sizeof(c))||!sync(true)){
            std::fprintf(stderr,"FAIL i=%u mode=%u box=%d\n",i,mode,box);
            return 71;
        }
    }
    assert(skipped && divided);
    std::printf("PASS 16384 CPU, call and memory checks, %u divided %u skipped\n",divided,skipped);
    trace=false;setup(a);X86_MEM32(0x2699e8)=0;
    for(int test:{0,1,2}){
        double t[2][7];
        X86_MEMF32(proj+60)=test==0?1:2;
        for(int r=0;r<7;r++)for(int j=0;j<2;j++){
            int k=(r+j)&1;
            auto fn=test==2?(k?fastbox:oldbox):(k?fast15:old15);
            X86Context c{};c.fcw=895;
            constexpr int n=100000;
            auto start=std::chrono::steady_clock::now();
            for(int i=0;i<n;i++){
                c.esp=2048;X86_MEM32(2052)=test==2?64:512;
                X86_MEMF32(128)=float(i&31);fn(c,a);
            }
            t[k][r]=std::chrono::duration<double,std::nano>(
                std::chrono::steady_clock::now()-start).count()/n;
        }
        for(auto& row:t)std::sort(row,row+7);
        std::printf("test %d original %.2f optimized %.2f ns\n",test,t[0][3],t[1][3]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="emit15-") as tmp:
    exe = Path(tmp) / "probe.exe"
    subprocess.run(["g++","-std=c++20","-O2","-fno-strict-aliasing","-fsigned-char",
                    "-ffp-contract=off","-fomit-frame-pointer","-fno-math-errno",
                    "-Iwork/runtime","-Iwork/generated","-x","c++","-","-o",exe],
                   input=cpp.encode("ascii"),check=True)
    subprocess.run([exe],check=True,timeout=40)
