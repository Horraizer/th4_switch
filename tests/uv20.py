"""Check the old and new UV decisions, including the production static cache."""
import os, subprocess, sys, tempfile
from pathlib import Path

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, str(Path("tools").resolve()))
import uv20

h = Path("work/switch/gfx_common.h").read_text("ascii")
base = uv20.common(h, str.replace, reverse=True)
assert base != h and uv20.common(base, str.replace) == uv20.common(h, str.replace) == h
cache = Path("tools/uv09.inc").read_text("ascii")
assert cache in Path("work/switch/deko.cpp").read_text("ascii")


def scan(src, name):
    code = src[src.index("bool UnitTexcoords("):src.index("constexpr uint32_t kTaddressWrap")]
    return "namespace " + name + " {\n" + code + cache + "}\n"


cpp = r"""
#include "gpu/geometry08.h"
#include "gpu/vertex.h"
#include <dxgiformat.h>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <limits>
using namespace gpu;
""" + scan(base,"old") + scan(h,"now") + r"""
using Fn=bool (*)(const State&,const Assembled&);
State s{};
Assembled a{};
std::vector<unsigned char> data(4097*32+1024);
void setup(unsigned count,unsigned stride=24,unsigned shift=0){
    s.vs_handle=0x142;
    a.regs=0x209; a.buffer_count=1; a.vertex_count=count;
    a.elements[0]={DXGI_FORMAT_R32G32B32_FLOAT,0,0};
    a.elements[3]={DXGI_FORMAT_B8G8R8A8_UNORM,0,12};
    a.elements[9]={DXGI_FORMAT_R32G32_FLOAT,0,uint16_t(stride-8)};
    a.buffers[0]={data.data()+shift,count*stride,stride};
}
void put(unsigned i,unsigned c,float v) {
    const auto& b=a.buffers[0];
    std::memcpy(data.data()+(b.src-data.data())+i*b.stride+a.elements[9].offset+4*c,&v,4);
}
void bench(unsigned count,bool outside,bool immutable=false){
    old::StaticUV before;
    now::StaticUV after;
    auto& view=thps::replay_geometry;
    view={data.data(),uint32_t(data.size()),1};
    setup(count);
    put(0,0,outside?1.25f:0.5f);
    double times[2][5];
    const unsigned n=2000000/(outside?8:count);
    for(unsigned i=0;i<5;i++) for(unsigned k=0;k<2;k++){
        auto mode=k^(i&1);
        Fn fn=mode?now::UnitTexcoords:old::UnitTexcoords;
        using Clock=std::chrono::steady_clock;
        auto t=Clock::now();
        unsigned sum=0;
        for(unsigned j=0;j<n;j++){
            asm volatile("" ::: "memory");
            if(immutable){
                ++view.generation;
                sum+=mode?after.Unit(s,a):before.Unit(s,a);
            }else sum+=fn(s,a);
        }
        times[mode][i]=std::chrono::duration<double,std::nano>(Clock::now()-t).count()/n;
        assert(sum==(outside?0:n));
    }
    for(auto& row:times) std::sort(row,row+5);
    view={};
    printf("%u verts outside=%d static_miss=%d ns/check %.2f -> %.2f\n",count,outside,immutable,times[0][2],times[1][2]);
}
void verify(){
    old::StaticUV before;
    now::StaticUV after;
    auto& view=thps::replay_geometry;
    view={data.data(),uint32_t(data.size()),1};
    auto check=[&](bool expected){
        assert(old::UnitTexcoords(s,a)==expected);
        assert(now::UnitTexcoords(s,a)==expected);
        assert(before.Unit(s,a)==expected);
        assert(after.Unit(s,a)==expected);
        assert(after.Unit(s,a)==expected);
    };
    using F=std::numeric_limits<float>;
    for(unsigned n:{0,1,2,3,4,5,7,8,9,15,16,31,32,33,4095,4096,4097}){
        for(unsigned stride:{8,23,24,28,32}){
            setup(n,stride,n%4);
            ++view.generation;
            bool valid=n && n<=4096;
            check(valid);
            if(!valid) continue;
            for(unsigned i:{0u,n/3,n/2,n-1}) for(unsigned c:{0,1}) {
                for(float f:{-0.f,-0.0001f,1.0001f,std::nextafter(-0.0001f,-1.f),
                             std::nextafter(1.0001f,2.f),F::quiet_NaN(),F::infinity(),-F::infinity()}){
                    put(i,c,f);
                    ++view.generation;
                    check(f>=-0.0001f && f<=1.0001f);
                }
                put(i,c,0.f);
                ++view.generation;
            }
            --a.buffers[0].bytes;
            check(false);
        }
    }
    setup(32);
    ++view.generation;
    check(true);
    for(auto& t:s.tss){
        t[kTssTexCoordIndex]=0x10000;check(false);t[kTssTexCoordIndex]=0;
        t[kTssTextureTransformFlags]=1;check(false);t[kTssTextureTransformFlags]=0;
        check(true);
    }
    // Same direct-mapped slot, different immutable byte range.
    unsigned at=1024;
    while((at*2654435761u)>>21)at+=16;
    assert(at+32*24<data.size());
    setup(32,24,at);put(29,1,2);check(false);
    setup(32);check(true);
    // A live pointer outside the view must be rescanned after each write.
    view.size=768;
    setup(32,24,at);check(false);
    put(29,1,0);check(true);
    a.vertex_count=7;
    for(unsigned i=0;i<7;i++) for(unsigned c:{0,1}){
        put(i,c,2);check(false);put(i,c,0);check(true);
    }
    // Mixed registers, second buffer, high register bit, aliased data.
    setup(32);
    a.regs|=0x8000;
    a.buffer_count=2;
    a.elements[15]={DXGI_FORMAT_R32G32_FLOAT,1,16};
    a.buffers[1]={data.data()+at,768,24};
    check(true);
    float outside=2;
    std::memcpy(data.data()+at+16,&outside,4);
    check(false);
    a.buffers[1]=a.buffers[0];
    check(true);
    a.vertices.resize(8);check(false);a.vertices.clear();
    a.buffers[1].src=nullptr;check(false);
    a.regs=9;check(false);
    // Overlapping stride uses the original scalar path.
    setup(8);
    a.buffers[0].stride=4;
    check(true);
    put(7,1,2);check(false);
    view={};
    std::fill(data.begin(),data.end(),0);
    puts("PASS UV vectors, bounds, transforms, aliases, mutations, generations, collisions");
}
int main(){
    verify();
    for(auto n:{4,8,32,256,4096})bench(n,false);
    bench(32,true);
    bench(32,false,true);
    bench(256,false,true);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-uv20-") as tmp:
    exe = Path(tmp)/"uv20.exe"
    env = dict(os.environ, TEMP=tmp, TMP=tmp, TMPDIR=tmp)
    subprocess.run(["g++","-std=c++20","-O2","-Iwork/runtime","-x","c++","-","-o",str(exe)],
                   input=cpp.encode("ascii"), env=env, check=True)
    subprocess.run([exe],cwd=tmp,env=env,check=True,timeout=25)
