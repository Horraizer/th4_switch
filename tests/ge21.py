"""Compare complete private 361EA entries, including aliasing and guest bank edges."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import ge21 as g
import geometry12
import pair17
import revert16
import stack10

unit = Path("work/generated/x86_recomp.14.cpp").read_text("ascii")
raw = g.original(unit)
assert raw != unit and g.overlay(raw) == g.overlay(unit) == unit
assert stack10.overlay(14, unit) == geometry12.overlay(unit, str.replace) == unit
assert pair17.overlay(unit) == revert16.overlay(14, unit) == unit
assert unit.count(g.CALL) == 3 and unit.count(g.HELPER) == 1
for bad in (raw.replace("// 000361EA ", "// missing ", 1),
            raw.replace("// 00036253 ", "// missing ", 1),
            unit.replace("dst21 = ctx.ecx", "dst21 = ctx.edx", 1),
            unit.replace(g.END, "", 1), unit.replace(g.CALL, "", 1)):
    assert bad not in (raw, unit)
    try:
        g.overlay(bad)
    except ValueError:
        continue
    raise AssertionError("Altered transfer accepted")

helper = unit[unit.index(g.START):unit.index(g.END)]
old = geometry12.body(raw, "361EA").replace("__imp__sub_000361EA", "prior")
new = geometry12.body(unit, "361EA").replace("__imp__sub_000361EA", "current")
cpp = r"""
#include "cpu/x86_ops.h"
#include <windows.h>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <vector>

using U=uint32_t;
using B=uint8_t;
static std::vector<B> calls;
static bool trace=true;
[[gnu::noinline]] static void stub(X86Context& c,B* base,U pc,U pop){
    if(trace){
        auto save=[](const void* data,U n){
            const auto* p=static_cast<const B*>(data);
            calls.insert(calls.end(),p,p+n);
        };
        save(&pc,4);save(&c,sizeof(c));save(base+c.esp,20);
        save(base+0x256f08,4096);
    }
    c.esp+=pop;
    c.eax=pc;
    c.edx=pc+23;
}
X86_FUNC(sub_000342C0){stub(ctx,base,1,4);}
X86_FUNC(sub_0003B5C0){stub(ctx,base,2,4);}
X86_FUNC(sub_0003CF20){stub(ctx,base,3,4);}
X86_FUNC(sub_00114910){stub(ctx,base,4,8);}
""" + old + helper + new + r"""
static B* bank(){
    auto p=static_cast<B*>(VirtualAlloc(nullptr,(1ull<<32)+4096,MEM_RESERVE,PAGE_NOACCESS));
    assert(p);
    return p;
}
static B *a=bank(), *b=bank();
static std::vector<size_t> pages;
static unsigned tests;
static void touch(U va,U len){
    for(U i=0;i<len;i+=4){
        const size_t p=thps_va(va+i);
        for(size_t j=p/4096;j<=(p+3)/4096;j++){
            if(std::find(pages.begin(),pages.end(),j)!=pages.end()) continue;
            pages.push_back(j);
            assert(VirtualAlloc(a+j*4096,4096,MEM_COMMIT,PAGE_READWRITE));
            assert(VirtualAlloc(b+j*4096,4096,MEM_COMMIT,PAGE_READWRITE));
        }
    }
}
constexpr U dst=0x256f38, src=0x60001, obj=0x50000, sp=0x30000;
static X86Context init(U input,U output,U desc,U n,bool change=false){
    pages.clear();
    for(auto p:{sp-16,0x25bd08u,0x40000u,0x236bbcu})touch(p,256);
    touch(0x256f08,4096);
    touch(desc,96);
    touch(output,48*n);
    touch(input,64*n);
    if(change)touch(src+4096,128);
    U random=143+tests;
    for(auto page:pages) for(U i=0;i<4096;i++){
        random=random*1664525u+1013904223u;
        a[page*4096+i]=B(random>>24);
    }
    B* base=a;
    X86Context c{};
    c.esp=sp;c.esi=desc;c.ecx=output+32;c.eax=input;c.ebp=random;c.ebx=tests&1;
    c.fsw=uint16_t(random);c.cf=1;c.zf=tests&1;c.sf=tests>>1&1;c.pf=1;
    X86_MEM32(desc+68)=input;X86_MEM32(desc+72)=n;X86_MEM32(desc+84)=0x40000;
    X86_MEM8(0x40000)=(tests&1)?0x80:0;
    X86_MEM8(sp+19)=tests&2;
    if(change){
        // First row writes a different source pointer and count.
        assert(output==desc+68);
        c.ebp=src+4096;
        X86_MEM32(input+16)=2;
        X86_MEM32(input+4)=0x40000;
    }
    for(auto p:pages)std::memcpy(b+p*4096,a+p*4096,4096);
    return c;
}
static void check(U input,U output,U desc,U n,bool change=false){
    auto c=init(input,output,desc,n,change);
    X86Context d; std::memcpy(&d,&c,sizeof(c));
    calls.clear();prior(c,a);auto expected=calls;
    calls.clear();current(d,b);
    assert(!calls.empty() && expected==calls && !std::memcmp(&c,&d,sizeof(c)));
    for(auto p:pages)assert(!std::memcmp(a+p*4096,b+p*4096,4096));
    ++tests;
}
static void bench(U n){
    trace=false;
    auto seed=init(src-1,dst,obj,n);
    U repeats=500000/(4+n);
    double times[2][11],ratios[11];
    for(U r=0;r<11;r++){
        uint64_t sums[2]{};
        for(U t=0;t<2;t++){
            U k=(t+r)&1;
            auto f=k?current:prior;
            auto* base=k?b:a;
            auto start=std::chrono::steady_clock::now();
            for(U i=0;i<repeats;i++){
                X86Context c=seed;c.ebp=i;
                X86_MEM32(src+3)=i+1;
                f(c,base);
                sums[k]+=c.eax+X86_MEM32(dst+16)+X86_MEM32(dst+48*n-4);
            }
            times[k][r]=std::chrono::duration<double,std::nano>(
                std::chrono::steady_clock::now()-start).count()/repeats;
        }
        assert(sums[0] && sums[0]==sums[1]);
        ratios[r]=times[1][r]/times[0][r];
    }
    for(auto& row:times)std::sort(row,row+11);
    std::sort(ratios,ratios+11);
    printf("rows %u median prior %.2f current %.2f ns/call paired ratio %.3f\n",
           n,times[0][5],times[1][5],ratios[5]);
}
int main(int argc,char**){
    for(U n:{1u,2u,7u,16u,64u})for(U i=0;i<16;i++)check(src+i,dst+i%5,obj+i,n);
    for(U start:{0x08000000u,0xf0000000u,0x80000000u})for(int i=-64;i<=64;i++)
        check(start+0x1000,0x80001000u+i,obj,3);
    for(U edge:{0x04000000u,0x08000000u,0x0c000000u,0xf0000000u,0xf4000000u,0u}){
        for(U back:{4u,16u,44u,48u,52u,56u,60u,64u}){
            check(edge-back,dst,obj,2);
            check(src,edge-back,obj,2);
            check(src,dst,edge-back,2);
        }
    }
    check(0x70000u,obj+68,obj,2,true);
    check(src,0x70000,0x256f04,4);
    printf("PASS %u context, call, stack, alias, repoint and bank differential cases\n",tests);
    if(argc==1)for(U n:{1u,4u,16u,64u})bench(n);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-ge21-") as tmp:
    exe = Path(tmp, "probe.exe")
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    for flags in ([], ["-DTHPS_REFERENCE_GE21"]):
        subprocess.run(["g++", "-std=c++20", "-O2", "-fno-strict-aliasing",
                        "-ffp-contract=off", "-Iwork/runtime", *flags, "-pipe", "-x", "c++",
                        "-", "-o", exe], input=cpp.encode("ascii"), env=env, check=True)
        subprocess.run([exe, *flags], env=env, check=True, timeout=30)
