"""Compare the actual Switch sampler decision against the uncached scanner."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
d = Path("work/switch/deko.cpp").read_text("ascii")
h = Path("work/switch/gfx_common.h").read_text("ascii")
cache = Path("tools/uv09.inc").read_text("ascii")
assert cache in d and "AnyStageWraps(s) && (static_uv ?" in d
bind = d.index("if (DkGpuAddr addr = core_.StaticVertex(")
assert bind < d.index("static_uv = true;") < d.index("vbuf[i] = addr;", bind)
src = r"""
#include "gpu/geometry08.h"
#include "gpu/vertex.h"
#include <dxgiformat.h>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <limits>
using namespace gpu;
static unsigned scans;
""" + h[h.index("bool UnitTexcoords("):h.index("constexpr uint32_t kTaddressWrap")].replace(
    "    bool any = false;", "    ++scans; bool any = false;") + cache + r"""
int main(int argc, char**) {
    State s;
    Assembled a;
    StaticUV cache;
    std::vector<float> data(4096*6,0.5f);
    auto* ptr=reinterpret_cast<uint8_t*>(data.data());
    s.vs_handle=0x142;
    a.regs=0x209; a.buffer_count=1; a.vertex_count=4096;
    a.elements[0]={DXGI_FORMAT_R32G32B32_FLOAT,0,0};
    a.elements[3]={DXGI_FORMAT_B8G8R8A8_UNORM,0,12};
    a.elements[9]={DXGI_FORMAT_R32G32_FLOAT,0,16};
    a.buffers[0]={ptr,4096*24,24};
    auto& v=thps::replay_geometry;
    v={ptr,4096*24,1};
    auto check=[&](bool expected,bool reuse) {
        assert(UnitTexcoords(s,a)==expected);
        auto n=scans;
        assert(cache.Unit(s,a)==expected);
        assert(scans==n+!reuse);
    };
    check(true,false);check(true,true);
    for(auto& t:s.tss) {
        t[kTssTexCoordIndex]=0x10000;check(false,true);t[kTssTexCoordIndex]=0;
        t[kTssTextureTransformFlags]=1;check(false,true);t[kTssTextureTransformFlags]=0;
        check(true,true);
    }
    data.back()=2; ++v.generation;
    check(false,false);check(false,true);
    --a.vertex_count;check(true,false);check(true,true);
    a.vertex_count=4096;
    for(float x:{-0.0001f,1.0001f,1.0002f,-0.001f,std::numeric_limits<float>::quiet_NaN()}) {
        ++v.generation; data.back()=x;
        bool e=x>=-0.0001f && x<=1.0001f;
        check(e,false);check(e,true);
    }
    // Same generation and same hash bucket but different start.
    a.vertex_count=32; a.buffers[0].bytes=32*24;
    check(true,false);
    unsigned at=16;
    while((at*2654435761u)>>21)at+=16;
    assert(at+32*24<v.size);
    ++v.generation;
    data[at/4+4]=2;
    check(true,false);
    a.buffers[0].src=ptr+at;check(false,false);check(false,true);
    a.buffers[0].src=ptr;check(true,false);
    // Live stream outside the immutable prefix, repointed without a lock.
    v.size=32*24;
    a.buffers[0].src=ptr+at;check(false,false);
    data[at/4+4]=0.5f;check(true,false);
    a.buffers[0].src=ptr;
    a.elements[9].offset=8;check(true,false);
    a.elements[9].offset=16;s.vs_handle=0x144;check(true,false);
    s.vs_handle=0x142;
    a.buffers[0].bytes=v.size=4096*24;
    a.vertex_count=7;check(true,false);
    puts("PASS static UV hits, threshold, NaN, texgen, matrix, collision and mutation");
    if(argc>1) {
        for(unsigned count:{8u,32u,256u}) {
            a.vertex_count=count;
            for(int mode=0;mode<2;++mode) {
                unsigned sum=0;
                auto begin=std::chrono::steady_clock::now();
                for(unsigned i=0;i<300000;++i) {
                    if(!(i%30))++v.generation;
                    sum+=mode ? cache.Unit(s,a) : UnitTexcoords(s,a);
                }
                double ns=std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-begin).count();
                assert(sum==300000);
                printf("%u vertices, cache %d: %.1f ns/draw\n",count,mode,ns/300000);
            }
        }
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-uv09-") as tmp:
    exe = Path(tmp) / "uv.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-x", "c++", "-", "-o", exe],
                   input=src.encode("ascii"), check=True)
    subprocess.run([exe, *sys.argv[1:]], check=True, timeout=30)
