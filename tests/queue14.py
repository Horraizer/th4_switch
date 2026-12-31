"""Compare scalar and vector index capture at the same sizes, including tiny strips."""
import os, subprocess, sys, tempfile
from pathlib import Path

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0,"tools")
import queue14

base=Path("tools/geometry08.h").read_text("ascii")
now=Path("work/runtime/gpu/geometry08.h").read_text("ascii")
assert queue14.overlay(base,str.replace)==now
assert "geometry_.Capture(cur_->geometry" in Path("work/runtime/gpu/render_thread.cpp").read_text("ascii")

cpp=r"""
#define NOMINMAX
#include <windows.h>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <vector>
#include "gpu/geometry08.h"
""" + base.replace("#pragma once","").replace("namespace thps {",
    "namespace baseline { using thps::SnapshotEqual;") + r"""
void verify(){
    auto* raw=(uint8_t*)VirtualAlloc(nullptr,73728,MEM_RESERVE,PAGE_NOACCESS);
    assert(raw && VirtualAlloc(raw+4096,65536,MEM_COMMIT,PAGE_READWRITE));
    auto* p=raw+4096;
    unsigned seed=177;
    for(unsigned i=0;i<65536;i++){
        seed=1664525u*seed+1013904223u;
        p[i]=uint8_t(seed>>24);
    }
    baseline::GeometryStore a;
    thps::GeometryStore b;
    baseline::GeometryBatch x;
    thps::GeometryBatch y;
    auto compare=[&](uint32_t key,uint8_t* src,uint32_t n,bool want){
        uint16_t l=99,h=77,j=l,k=h;
        uint32_t u=777,v=u;
        bool ok=a.Capture(x,1,key,n,src,u,&l,&h);
        assert(ok==want && b.Capture(y,1,key,n,src,v,&j,&k)==ok);
        assert(u==v && l==j && h==k && x.view.size==y.view.size);
        assert(a.filled==b.filled && a.index_reused==b.index_reused);
        if(!ok) return;
        assert(!memcmp(src,x.Resolve(u,n),n) && !memcmp(src,y.Resolve(v,n),n));
        for(unsigned t=n;t<((n+15)&~15u);t++) assert(y.view.data[v+t]==0);
        auto pos=v;
        src[n-1]^=128;
        assert(!a.Capture(x,2,key,n,src,u,&l,&h));
        assert(!b.Capture(y,2,key,n,src,v,&j,&k));
        assert(y.view.data[pos+n-1]!=src[n-1]);
        assert(!memcmp(x.view.data+pos,y.view.data+pos,n));
        src[n-1]^=128;
        assert(a.Capture(x,3,key,n,src,u,&l,&h));
        assert(b.Capture(y,3,key,n,src,v,&j,&k));
        assert(u==pos && v==pos && l==j && h==k);
        assert(!memcmp(x.Resolve(u,n),y.Resolve(v,n),n));
    };
    compare(7,p,32,false);
    a.Enable(); b.Enable();
    for(auto n:{0u,2u,4u,5u,7u,15u,29u,31u,33u,65537u,65538u}) compare(1,p,n,false);
    unsigned seq=0;
    auto check=[&](uint8_t* s,unsigned n){
        // Distinct buckets isolate first fill from the collision policy.
        compare((++seq<<19)^((n|thps::kSavedSpan)*31u),s,n,true);
    };
    for(unsigned n=6;n<=516;n+=2) check(p+65536-n,n);
    for(unsigned n=6;n<=30;n+=2){
        check(p,n);
        for(unsigned i=0;i<16;i++) check(p+i,n);
    }
    for(unsigned n:{1024u,4094u,4096u,16384u,65534u,65536u}) check(p+65536-n,n);
    for(unsigned i=0;i<16;i++) for(unsigned j=0;j<8;j++) check(p+i,32+2*j);
    for(unsigned i=0;i<54;i++){
        memset(p+1,0x81,108);
        uint16_t low=1,high=65535;
        memcpy(p+1+2*i,&low,2);
        memcpy(p+1+2*((i+27)%54),&high,2);
        check(p+1,108);
    }
    x.Clear(); y.Clear();
    assert(VirtualFree(raw,0,MEM_RELEASE));
    puts("PASS guarded spans, tails, alignment, unsigned extrema, mutations, hits and padding");
}
template<class Store,class Batch>
double measure(const uint8_t* bytes,unsigned n,unsigned hot,unsigned long long& sum){
    using Clock=std::chrono::steady_clock;
    constexpr unsigned draws=1600,rounds=16;
    double ns=0; sum=0;
    for(unsigned r=0;r<rounds;r++){
        Store cache; Batch batch;
        cache.Enable();
        auto pass=[&]{
            for(unsigned i=0;i<draws;i++){
                uint16_t lo,hi; uint32_t at;
                auto* src=bytes+i*n;
                // Hold bucket collisions constant across trials.
                auto key=(i<<19)^((n|thps::kSavedSpan)*31u);
                assert(cache.Capture(batch,1,key,n,src,at,&lo,&hi));
                sum+=lo+hi+at+batch.view.data[at+n-1];
            }
        };
        if(hot){auto saved=sum; pass(); sum=saved;}
        auto t=Clock::now();
        pass();
        ns+=std::chrono::duration<double,std::nano>(Clock::now()-t).count();
        assert(cache.filled==draws*n);
        assert(cache.index_reused==hot*draws*n);
    }
    return ns/(draws*rounds);
}
int main(int argc,char**){
    if(argc==2){verify();return 0;}
    std::vector<uint8_t> bytes(1600*2048+1);
    for(unsigned i=0;i<bytes.size();i++) bytes[i]=uint8_t(i*73u+(i>>3));
    for(auto n:{6u,8u,16u,22u,30u,32u,108u,512u,2048u}) for(unsigned hot:{0u,1u}){
        double t[2][9];
        for(int r=0;r<9;r++){
            unsigned long long sum[2]{};
            for(int k=0;k<2;k++){
                int fast=(k+r)&1;
                t[fast][r]=fast?
                    measure<thps::GeometryStore,thps::GeometryBatch>(bytes.data()+1,n,hot,sum[1]):
                    measure<baseline::GeometryStore,baseline::GeometryBatch>(bytes.data()+1,n,hot,sum[0]);
            }
            assert(sum[0]==sum[1] && sum[0]);
        }
        for(auto& row:t) std::sort(row,row+9);
        printf("%u indices %s median old %.1f new %.1f ns/capture\n",n/2,hot?"hit":"fill",t[0][4],t[1][4]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-queue14-") as tmp:
    env=dict(os.environ,TMP=tmp,TEMP=tmp,TMPDIR=tmp)
    env.pop("THPS_VERIFY_STATIC",None)
    exe=Path(tmp)/"check.exe"
    subprocess.run(["g++","-std=c++20","-O3","-msse4.1","-Iwork/runtime","-Iwork/runtime/gpu",
                    "-x","c++","-","-o",str(exe)],input=cpp.encode("ascii"),check=True,env=env)
    subprocess.run([exe,"verify"],cwd=tmp,env=dict(env,THPS_VERIFY_STATIC="1"),check=True,timeout=15)
    subprocess.run([exe],cwd=tmp,env=env,check=True,timeout=55)
