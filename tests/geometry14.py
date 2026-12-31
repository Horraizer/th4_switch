"""Compare generated state dispatchers, including aliases, calls and flags."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import geometry14 as g
import bind12
import stack10

unit = Path("work/generated/x86_recomp.16.cpp").read_text("ascii")
raw = g.original(unit)
assert raw != unit and g.overlay(raw, str.replace) == g.overlay(unit, str.replace) == unit
assert bind12.overlay(stack10.overlay(16, unit), str.replace) == unit
old = g.body(raw)
new = unit.split(g.MID)[1].split(g.TAIL)[0]
assert new.count("reinterpret_cast<x86_u32u*>") == 25
for bad in (unit.replace(g.TAIL, ""), raw.replace(old, old.replace("ctx.ecx","ctx.esi",1)),
            unit.replace("si14 = low14", "si14 = key14", 1)):
    assert bad not in (raw, unit)
    try:
        g.overlay(bad, str.replace)
    except ValueError:
        continue
    raise AssertionError("Accepted changed helper")

cpp = r"""
#include "stack10.h"
#include <windows.h>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <vector>
static bool trace=true;
static std::vector<uint32_t> calls;
static void call(X86Context& c,uint8_t* base,uint32_t pc,unsigned pop){
    if(trace){
        calls.push_back(pc);
        for(auto r:{c.eax,c.ebx,c.ecx,c.edx,c.esi,c.edi,c.esp,c.ebp,c.cf,c.zf,c.of,c.pf,c.sf})
            calls.push_back(r);
        for(int j=0;j<4;j++)calls.push_back(X86_MEM32(c.esp+4*j));
        X86_MEM32(c.esp+pop)^=0x55;
    }
    c.esp+=pop;c.edx=pc;
}
void x86_icall(X86Context& c,uint8_t* b,uint32_t pc){call(c,b,pc,0);}
X86_FUNC(sub_001149A0){call(ctx,base,1,8);}
X86_FUNC(sub_00114570){call(ctx,base,2,4);}
X86_FUNC(sub_0010D929){call(ctx,base,3,8);}
X86_FUNC(sub_0003B8A6){call(ctx,base,4,0);}
X86_FUNC(sub_0003B881){call(ctx,base,5,0);}
""" + old.replace(g.NAME,"before14") + new.replace(g.NAME,"after14") + r"""
constexpr unsigned jump=0x3b964,index14=0x3b984,slot=0x25bc7c;
static auto alloc(){
    auto* p=(uint8_t*)VirtualAlloc(nullptr,1ull<<32,MEM_RESERVE,PAGE_NOACCESS);
    assert(p && VirtualAlloc(p,0x300000,MEM_COMMIT,PAGE_READWRITE));
    for(unsigned at:{0x07fff000u,0x08000000u,0x80000000u,0x83fff000u,
                     0x0c000000u,0xeffff000u,0xf4000000u,0xfffff000u})
        assert(VirtualAlloc(p+at,4096,MEM_COMMIT,PAGE_READWRITE));
    return p;
}
int main(){
    auto* a=alloc();auto* b=alloc();uint8_t* base=a;
    unsigned n=0,seen=0;
    for(unsigned edge:{512u,513u,slot,0x122e20u,jump,index14,0x08000000u,
                       0x0c000000u,0xf0000000u,0xf4000000u,0u}){
        for(unsigned addr:{0x3b67eu,0x3b6deu,0x3b741u,0x3b7e0u,0x3b8c8u,
                           0x3b660u,0x3b906u,0x3b960u,0x12345u}){
            for(unsigned i=0;i<152;i++){
                X86Context c{},d{};
                c.esp=edge+4*((i/3)%7)-12;c.esi=i*37;c.edi=~i;c.eax=i*13;c.edx=7;
                c.cf=i&1;c.of=(i>>1)&1;c.zf=(i>>2)&1;c.sf=1;c.pf=1;
                unsigned key=i%38, val=(i/38)*0x10001;
                std::memset(a+0x25bc00,0,256);
                std::memset(a+0x3b900,0,1280);
                unsigned selector=(i%9==0)?255:i%8;
                if(key && key<=35)X86_MEM8(index14+key-1)=selector;
                X86_MEM32(jump+4*selector)=addr;
                X86_MEM32(c.esp+4)=key;X86_MEM32(c.esp+8)=val;
                std::memcpy(&d,&c,sizeof(c));
                auto sync=[&](bool check){
                    bool ok=true;
                    auto region=[&](unsigned p,unsigned len){
                        if(check)ok &= !std::memcmp(a+p,b+p,len);
                        else std::memcpy(b+p,a+p,len);
                    };
                    region(0x25bc00,256);region(0x3b900,1280);region(0x121000,0x3000);
                    for(int j=-32;j<32;j+=4)region(thps_va(edge+j),4);
                    return ok;
                };
                sync(false);calls.clear();before14(c,a);auto expected=calls;
                if(!expected.empty())++seen;
                calls.clear();after14(d,b);
                if(!sync(true)||expected!=calls||std::memcmp(&c,&d,sizeof(c))){
                    std::fprintf(stderr,"FAIL esp %x dest %x i %u\n",edge,addr,i);
                    return 71;
                }
                ++n;
            }
        }
    }
    assert(seen && seen<n);
    std::printf("PASS %u CPU, calls and memory checks, %u with calls\n",n,seen);
    trace=false;
    for(unsigned j=0;j<4;j++){
        X86_MEM8(index14+3+j)=0;X86_MEM8(index14+7+j)=1;
        X86_MEM32(slot+4*j)=0;X86_MEM32(slot+16+4*j)=0;
    }
    X86_MEM32(jump)=0x3b7e0;X86_MEM32(jump+4)=0x3b8c8;
    for(unsigned change:{0u,1u}){
        double t[2][7];
        for(int r=0;r<7;r++)for(int j=0;j<2;j++){
            int k=(j+r)&1;
            auto fn=k?after14:before14;
            X86Context c{};c.esi=4;c.edi=10;
            constexpr int reps=1000000;
            auto start=std::chrono::steady_clock::now();
            for(int i=0;i<reps;i++){
                c.esp=512;
                X86_MEM32(516)=4+((i>>1)&3)+4*(i&1);
                X86_MEM32(520)=change*((i>>3)&1);
                fn(c,base);
            }
            t[k][r]=std::chrono::duration<double,std::nano>(
                std::chrono::steady_clock::now()-start).count()/reps;
        }
        for(auto& row:t)std::sort(row,row+7);
        std::printf("changing %u old/new %.2f/%.2f ns\n",change,t[0][3],t[1][3]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="geometry14-") as tmp:
    exe = Path(tmp) / "probe.exe"
    subprocess.run(["g++","-std=c++20","-O2","-fno-strict-aliasing","-ffp-contract=off",
                    "-Iwork/runtime","-Iwork/generated","-x","c++","-","-o",exe],
                   input=cpp.encode("ascii"),check=True)
    subprocess.run([exe],check=True,timeout=30)
