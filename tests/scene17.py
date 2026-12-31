"""Compare material -> texture + state dispatch using runtime stack addresses."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import scene17 as g
import bind12
import geometry12
import geometry14
import traverse11
import stack10

units = {}
for i, n in ((14, 3), (16, 2), (17, 4)):
    text = Path(f"work/generated/x86_recomp.{i}.cpp").read_text("ascii")
    raw = g.original(text)
    assert raw != text and g.overlay(raw, n) == g.overlay(text, n) == text
    for bad in (text.replace(g.NEW, g.OLD, 1), text.replace(g.NEW, "0xfffffffu", 1)):
        try:
            g.overlay(bad, n)
        except ValueError:
            continue
        raise AssertionError("Missed changed scene guard")
    for inp in (text, raw):
        if i == 14:
            out = geometry12.overlay(stack10.overlay(i, inp), str.replace)
        if i == 16:
            out = geometry14.overlay(bind12.overlay(stack10.overlay(i, inp), str.replace), str.replace)
        if i == 17:
            out = traverse11.overlay(inp, str.replace)
        assert out == text
    units[i] = text

cpp = r"""
#include "stack10.h"
#include <windows.h>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <vector>
static bool trace=true;
static std::vector<unsigned> calls;
static void stub(X86Context& c,uint8_t* base,unsigned pc,unsigned pop){
    if(trace){
        calls.push_back(pc);
        for(auto v:{c.eax,c.ebx,c.ecx,c.edx,c.esi,c.edi,c.ebp,c.esp,c.cf,c.of,c.pf,c.zf,c.sf})
            calls.push_back(v);
        for(int j=0;j<6;j++)calls.push_back(X86_MEM32(c.esp+4*j));
        for(int j=0;j<16;j++)calls.push_back(X86_MEM32(0x25bcc8+4*j));
    }
    if(pc==0x3b881 || pc==0x3b8a6){
        c.edi=X86_MEM32(c.esp);c.esi=X86_MEM32(c.esp+4);
    }
    c.eax=pc;c.ecx=3;c.edx=pc^0x55;c.esp+=pop;
}
void x86_icall(X86Context&,uint8_t*,uint32_t){std::abort();}
"""
for pop, targets in ((4,(0x3b2c0,0x36be0,0x36ce0,0x114570)),
                     (8,(0x1149a0,0x10d929)),
                     (12,(0x118990,0x118b40,0x118260,0x114e30,0x3b881,0x3b8a6))):
    for pc in targets:
        cpp += f"X86_FUNC(sub_{pc:08X}) {{stub(ctx,base,{pc},{pop});}}\n"
parts = (geometry12.body(units[16], "3B280") +
         units[16].split(geometry14.MID)[1].split(geometry14.TAIL)[0] +
         geometry12.body(units[14], "36E70"))
for name, source in (("prior", g.original(parts)), ("fast", parts)):
    for pc in ("3B280", "3B640", "36E70"):
        source = source.replace("__imp__sub_000"+pc, name+pc)
        source = source.replace("sub_000"+pc+"(", name+pc+"(")
    cpp += source

cpp += r"""
constexpr unsigned stack=0xd0100000u, mat=0x2000;
static auto alloc(){
    auto* p=(uint8_t*)VirtualAlloc(nullptr,1ull<<32,MEM_RESERVE,PAGE_NOACCESS);
    assert(p && VirtualAlloc(p,0x300000,MEM_COMMIT,PAGE_READWRITE));
    return p;
}
static void setup(uint8_t* base,unsigned mode,unsigned layers){
    X86_MEM32(mat+4)=layers;
    X86_MEM32(0x25bd10)=mode&8?2:0;
    X86_MEM32(0x7010)=mode&1;X86_MEM32(0x7014)=mode&4;
    X86_MEM32(0x3b964)=0x3b960;X86_MEM32(0x3b968)=0x3b7e0;X86_MEM32(0x3b96c)=0x3b8c8;
    for(unsigned i=0;i<4;i++){
        X86_MEM8(0x3b984+3+i)=1;X86_MEM8(0x3b984+7+i)=2;
        X86_MEM32(mat+24+i*4)=(mode+i)&0x89;
        X86_MEM32(mat+40+i*4)=(mode&16)&&!(i&1)?0:0x7000;
        X86_MEM32(mat+136+4*i)=mode%3;X86_MEM32(mat+184+4*i)=mode&2;
        X86_MEM32(mat+168+i*4)=0x8000;
        for(unsigned k=0;k<3;k++)X86_MEM32(mat+56+12*i+4*k)=mode*31+i*3+k;
    }
}
int main(){
    auto* a=alloc();auto* b=alloc();unsigned checks=0;
    constexpr unsigned mask=MASK17;
    assert((stack&mask)<=0x07ffff8cu);
    for(unsigned bank=0;bank<64;bank++)
        for(unsigned n:{12u,20u,116u})for(int j=-120;j<=120;j++){
            unsigned start=(bank<<26)+j;
            if((start&mask)<=0x08000000u-n)
                for(unsigned k=0;k<n;k++)assert(thps_va(start+k)==start+k);
        }
    for(unsigned edge:{stack,0xd8000000u,0xd0000000u,0x08000000u,0xf0000000u,
                       0x0c000000u,0xf4000000u,0x80000000u,0u}){
        for(auto p:{a,b})for(unsigned off:{thps_va(edge-4096),thps_va(edge)})
            assert(VirtualAlloc(p+off,4096,MEM_COMMIT,PAGE_READWRITE));
        for(unsigned i=0;i<256;i++){
            setup(a,13*i,i%5);
            X86Context c{},d{};
            c.esp=edge+4*(i%32);c.ecx=mat;c.esi=i;c.edi=~i;c.ebp=7;c.ebx=55;
            c.fcw=i&1?127:639;c.top=i%8;c.fsw=i;c.cf=c.pf=i&1;c.sf=c.of=c.zf=(i>>1)&1;
            std::memcpy(&d,&c,sizeof(c));
            auto sync=[&](bool check){
                bool ok=true;
                for(unsigned p:{0x2000u,0x7000u,0x8000u,0x122000u,0x123000u,0x25b000u,
                                0x3b000u,0x1ad000u,thps_va(edge-4096),thps_va(edge)}){
                    if(check)ok &= !std::memcmp(a+p,b+p,4096);
                    else std::memcpy(b+p,a+p,4096);
                }
                return ok;
            };
            sync(false);calls.clear();prior36E70(c,a);auto expected=calls;
            calls.clear();fast36E70(d,b);
            if(calls!=expected||std::memcmp(&c,&d,sizeof(c))||!sync(true)){
                std::fprintf(stderr,"FAIL %x %u\n",edge,i);return 71;
            }
            ++checks;
        }
    }
    std::printf("PASS %u material CPU, calls and memory checks\n",checks);
    trace=false;
    for(unsigned mode:{4u,16u}){
        setup(a,mode,4);
        double t[2][7];
        for(int r=0;r<7;r++)for(int j=0;j<2;j++){
            int k=(r+j)&1;
            auto fn=k?fast36E70:prior36E70;
            X86Context c{};c.fcw=639;
            constexpr int n=100000;
            auto start=std::chrono::steady_clock::now();
            for(int i=0;i<n;i++){c.esp=stack;c.ecx=mat;fn(c,a);}
            t[k][r]=std::chrono::duration<double,std::nano>(
                std::chrono::steady_clock::now()-start).count()/n;
        }
        for(auto& row:t)std::sort(row,row+7);
        std::printf("mode %u old/new %.2f/%.2f ns\n",mode,t[0][3],t[1][3]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="scene17-") as tmp:
    exe = Path(tmp) / "probe.exe"
    subprocess.run(["g++","-std=c++20","-O2","-ffp-contract=off","-fno-strict-aliasing",
                    "-Iwork/runtime","-Iwork/generated","-x","c++","-","-o",exe],
                   input=cpp.replace("MASK17",g.NEW).encode("ascii"),check=True)
    subprocess.run([exe],check=True,timeout=30)
