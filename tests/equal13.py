"""Check the exact bytes compared by both snapshot users, including unaligned tails."""
from pathlib import Path
import os
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
assert Path("tools/equal13.h").read_bytes()==Path("work/runtime/gpu/equal13.h").read_bytes()
assert "thps::SnapshotEqual(" in Path("work/switch/gfx_common.h").read_text("ascii")
assert "SnapshotEqual(" in Path("work/runtime/gpu/geometry08.h").read_text("ascii")
cpp = r"""
#include "gpu/equal13.h"
#include <windows.h>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <vector>
static bool original(const void* a,const void* b,size_t n){return !std::memcmp(a,b,n);}
int main(){
    auto window=[](){
        auto* m=(uint8_t*)VirtualAlloc(nullptr,73728,MEM_RESERVE,PAGE_NOACCESS);
        assert(m && VirtualAlloc(m+4096,65536,MEM_COMMIT,PAGE_READWRITE));
        return m+4096;
    };
    auto* a=window();
    auto* b=window();
    unsigned checks=0;
    for(unsigned i=0;i<65536;++i)a[i]=((i*733u)^i>>3)&255;
    for(unsigned n=0;n<=65536;n+=n<1024?1:64) {
        auto* p=a+65536-n;
        auto* q=b+65536-n;
        if(n)std::memcpy(q,p,n);
        assert(thps::SnapshotEqual(p,q,n));
        if(n)for(unsigned i:{0u,n/2,n-1}){
            q[i]^=8;
            assert(!thps::SnapshotEqual(p,q,n));
            q[i]^=8;
        }
        ++checks;
    }
    for(unsigned i=0;i<16;i++)for(unsigned j=0;j<16;j++){
        auto* p=a+i;
        auto* q=b+j;
        std::memcpy(q,p,513);
        for(unsigned k=0;k<513;++k){
            assert(thps::SnapshotEqual(p,q,k));
            q[k]^=1;
            assert(!thps::SnapshotEqual(p,q,513));
            q[k]^=1;
            ++checks;
        }
    }
    printf("PASS %u guarded windows, tails and mutation checks\n",checks);
    std::memcpy(b,a,65536);
    for(unsigned n:{128u,512u,2048u,16384u,65536u}) {
        double samples[2][7];
        unsigned reps=32000000/n;
        for(int i=0;i<7;i++)for(int r=0;r<2;r++){
            auto mode=(i+r)&1;
            auto fn=mode?thps::SnapshotEqual:original;
            auto begin=std::chrono::steady_clock::now();
            unsigned sum=0;
            for(unsigned k=0;k<reps;k++){
                unsigned j=(k*n)&65535;
                sum+=fn(a+j,b+j,n);
            }
            samples[mode][i]=std::chrono::duration<double,std::nano>(
                std::chrono::steady_clock::now()-begin).count()/reps;
            assert(sum==reps);
        }
        for(auto& s:samples)std::sort(s,s+7);
        printf("Host %u B original %.2f current %.2f ns\n",n,samples[0][3],samples[1][3]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="equal13-") as tmp:
    exe=Path(tmp)/"checks.exe"
    subprocess.run(["g++","-std=c++20","-O3","-Iwork/runtime","-x","c++","-","-o",exe],
                   check=True,input=cpp.encode("ascii"))
    subprocess.run([exe],check=True,timeout=30)
