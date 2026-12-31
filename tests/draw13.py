"""Compare actual XDK stack arguments, including both guest aliases and wrap."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0,"tools")
import draw13

for which in ("test", "runtime/xdk"):
    s=Path("work",which,"d3d8.cpp").read_text("ascii")
    assert s.count(draw13.WORDS)==1
    raw=s
    for old,new in reversed(draw13.CHANGES):
        assert raw.count(new)==1
        raw=raw.replace(new,old)
    assert draw13.runtime("xdk/d3d8.cpp",raw,str.replace)==s
    try:
        draw13.runtime("xdk/d3d8.cpp",raw.replace(draw13.INDEXED,""),str.replace)
    except ValueError:
        pass
    else:
        raise AssertionError("Accepted a changed draw")
    for name in ("DrawVertices","DrawIndexedVertices"):
        fn=s.split("HLE_STDCALL(D3DDevice_"+name+", 3) {")[1].split("\n}")[0]
        assert fn.index("lock(g_lock)")<fn.index("Walk(end)")<fn.index("SyncDeferred()")<fn.index("DrawWords13(a)")

cpp=r"""
#include "xdk/hle.h"
#include <array>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <windows.h>

using namespace kernel;
namespace kernel { uint8_t* g_base; }
""" + draw13.WORDS + r"""
using Triple=std::array<uint32_t,3>;
static Triple prior(const Args& a){return {a[0],a[1],a[2]};}
int main(){
    g_base=(uint8_t*)VirtualAlloc(nullptr,1ull<<32,MEM_RESERVE,PAGE_NOACCESS);
    assert(g_base);
    unsigned checks=0;
    for(uint32_t edge:{0x20000u,0x04000000u,0x08000000u,0x0c000000u,0xf0000000u,0xf4000000u,0u}){
        for(auto p:{thps_va(edge-4096u),thps_va(edge)}){
            assert(VirtualAlloc(g_base+p,p==0xfffff000u?4096:8192,MEM_COMMIT,PAGE_READWRITE));
        }
        X86Context c{};
        Args a{c};
        for(unsigned n=0;n<1024;n++){
            c.esp=edge-38+(n%65);
            if(edge==0 && c.esp>=0xffffffefu && ((c.esp+4)&3)) continue;
            W32(c.esp+4,n);W32(c.esp+8,~n);W32(c.esp+12,n*123457u);
            const auto expected=prior(a);
            assert(DrawWords13(a)==expected);
            ++checks;
        }
    }
    const Triple mapped={43,28,99};
    assert(DrawWords13(mapped)==mapped);
    printf("PASS %u stack reads, mapped fallback, offsets and aliases\n",checks);
    X86Context c{};
    Args a{c};
    double cost[2][7];
    unsigned check=0;
    for(unsigned n=0;n<4096;n+=4)W32(0x20000+n,123u*n);
    for(unsigned j=0;j<7;++j)for(unsigned i=0;i<2;++i){
        unsigned m=(j+i)&1;
        Triple (*fn)(const Args&)=m?DrawWords13<Args>:prior;
        auto start=std::chrono::steady_clock::now();
        unsigned sum=0;
        for(unsigned k=0;k<1000000;++k){
            c.esp=0x20000+(k&255)*8;
            auto v=fn(a);
            sum+=v[0]+v[1]+v[2];
        }
        cost[m][j]=std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-start).count()/1000000;
        if(!j&&!i)check=sum;
        assert(sum==check && sum);
    }
    for(auto& v:cost)std::sort(v,v+7);
    printf("Host arguments old %.2f new %.2f ns\n",cost[0][3],cost[1][3]);
}
"""
with tempfile.TemporaryDirectory(prefix="draw13-") as tmp:
    exe=Path(tmp)/"probe.exe"
    subprocess.run(["g++","-std=c++20","-O2","-Iwork/runtime","-Iwork/generated",
                    "-x","c++","-","-o",exe],input=cpp.encode("ascii"),check=True)
    subprocess.run([exe],check=True,timeout=30)
