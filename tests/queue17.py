"""Byte and replay equivalence at real StoreDelta and Op::State boundaries."""
from pathlib import Path
import os, subprocess, sys, tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import queue17 as patch

path = "gpu/render_thread.cpp"
q = (Path("work/runtime") / path).read_text("ascii")
assert q.count(patch.NEW) == q.count(patch.FAST) == 1
old = q.replace(patch.NEW, patch.OLD).replace(patch.FAST, patch.COPY)
old = old.replace(patch.BOUNDARY, patch.MERGE)
assert patch.runtime(path, old, str.replace) == patch.runtime(path, q, str.replace) == q
assert patch.runtime("other", old, str.replace) == old
try:
    patch.runtime(path, old.replace(patch.COPY, ""), str.replace)
except ValueError:
    pass
else:
    raise AssertionError("Missing replay site accepted")


def part(src, a, b):
    pos = src.index(a)
    return src[pos:src.index(b, pos)]


def probe(name, src):
    return "struct " + name + r""" {
    State sent_, state_;
    Batch b, *cur_=&b;
    uint64_t g_state_generation=0, g_vsc_generation=0;
    uint32_t Resolve(const uint8_t* p) {
        uint32_t h;
        std::memcpy(&h,p,4);
        return h ^ 0x80000000u;
    }
""" + part(src, "    void StoreDelta(", "    // what changed since") + r"""
    [[gnu::noinline]] void record(const State& s, const Range* rs, size_t n) {
        b.bytes.clear();
        for (size_t i=0;i<n;i++)
            StoreDelta((const uint8_t*)&sent_+rs[i].off,(const uint8_t*)&s+rs[i].off,rs[i].len);
    }
    [[gnu::noinline]] void replay(const Batch& b, const Cmd& c) {
""" + part(src, "        const uint8_t* data = b.bytes.data() + c.data;", "            case Op::Lists:") + r"""
            default: assert(false);
        }
    }
};
"""


h = Path("work/switch/gfx_common.h").read_text("ascii")
sampler = part(h, "bool UnitTexcoords(", "constexpr uint32_t kFmtD16")
start = "        const bool separate = prim == 5"
decision = part(q, start, "            Put(src, bytes);")
assert q.index(start) > q.index("bool DrawLists(")
cpp = r"""
#include <dxgiformat.h>
#include "gpu/vertex.h"
#include "gpu/geometry08.h"
#include <algorithm>
#include <bit>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <smmintrin.h>
using namespace gpu;
""" + part(q, "constexpr uint32_t kHeaderBytes", "// the recording's own timing") + \
    probe("Old", old) + probe("New", q) + r"""
""" + sampler + r"""
static bool canMerge(State& s,unsigned prim) {
    Cmd t{Op::Lists}, *tail=&t;
    t.a=prim;
    t.c=3; t.data=0; t.size=0;
    Batch b, *cur_=&b;
    unsigned res=0,count=3;
    auto MatchesQuad=[](const State&,unsigned){return true;};
""" + decision + r"""
        return true;
    }
    return false;
}
static void samplerBoundary(){
    State s{};
    s.tss[0][kTssAddressU]=kTaddressWrap;
    assert(AnyStageWraps(s));
    s.streams[0].stride=16;
    assert(canMerge(s,5));
    for(unsigned stride:{24u,28u}){
        s.streams[0].stride=stride;
        s.vs_handle=stride==24?0x142:0x144;
        Assembled a;
        a.regs=1u<<9; a.buffer_count=1;
        a.elements[9]={DXGI_FORMAT_R32G32_FLOAT,0,uint16_t(stride-8)};
        std::vector<uint8_t> data(6*stride,0);
        float outside=1.25f;
        std::memcpy(data.data()+6*stride-8,&outside,4);
        a.buffers[0]={data.data(),6*stride,stride};
        a.vertex_count=3;
        assert(UnitTexcoords(s,a));
        a.vertex_count=6;
        assert(!UnitTexcoords(s,a));
        assert(!canMerge(s,5) && canMerge(s,8));
    }
    puts("PASS mixed UV clamp and wrap draw boundaries");
}
constexpr size_t rs=offsetof(State,rs), vs=offsetof(State,vsc), st=offsetof(State,streams);
void verify(){
    Old a; New b;
    State s{};
    uint32_t seed=1;
    auto next=[&]{return seed=seed*1664525u+1013904223u;};
    for(unsigned pass=0;pass<3000;pass++){
        Range r[48];
        unsigned n=1+pass%48;
        for(unsigned i=0;i<n;i++){
            size_t size=1+((pass+i)%64);
            size_t at=(i%3==0?vs:i%3==1?rs:st) + next()%64;
            r[i]={at,size};
            for(unsigned j=0;j<size;j++) ((uint8_t*)&s)[at+j]=next()>>24;
        }
        a.record(s,r,n); b.record(s,r,n);
        if(pass%7==0){
            uint32_t h[8]={kHeaderRecord|uint32_t(offsetof(State,textures)),24,next()};
            for(auto v:{&a.b.bytes,&b.b.bytes}){
                auto p=(uint8_t*)h;
                v->insert(v->end(),p,p+sizeof h);
            }
        }
        assert(a.b.bytes==b.b.bytes);
        Cmd c{Op::State}; c.size=uint32_t(a.b.bytes.size());
        a.replay(a.b,c); b.replay(b.b,c);
        assert(a.g_state_generation==b.g_state_generation && a.g_vsc_generation==b.g_vsc_generation);
        for(size_t at:{rs,vs,st}){
            assert(!memcmp((uint8_t*)&a.sent_+at,(uint8_t*)&b.sent_+at,128));
            assert(!memcmp((uint8_t*)&a.state_+at,(uint8_t*)&b.state_+at,128));
        }
        assert(a.state_.textures==b.state_.textures);
    }
    std::puts("PASS 3000 batches, sizes 1..64, unaligned, overlaps, headers, generations");
}
template<class P> double bench(const Range* r,int n,bool replay){
    P p; State s;
    s.rs[0]=99;
    p.record(s,r,n);
    Cmd c{Op::State}; c.size=uint32_t(p.b.bytes.size());
    constexpr int loops=180000;
    auto start=std::chrono::steady_clock::now();
    if(replay) for(int i=0;i<loops;i++) p.replay(p.b,c);
    else for(int i=0;i<loops;i++) p.record(s,r,n);
    auto dt=std::chrono::steady_clock::now()-start;
    assert((replay?p.state_:p.sent_).rs[0]==99);
    return std::chrono::duration<double,std::nano>(dt).count()/(n*loops);
}
int main(){
    verify();
    samplerBoundary();
    Range groups[][6]={
        {{rs,64},{vs,64},{rs+64,64},{vs+64,64},{rs+128,64},{vs+128,64}},
        {{rs,16},{st,16},{rs+64,16},{vs,16},{rs+128,16},{st+16,16}},
        {{rs,64},{st,4},{vs,64},{rs+128,24},{st+16,16},{rs+64,64}},
        {{rs,24},{st,4},{vs,8},{rs+128,24},{st+16,4},{rs+64,8}}
    };
    for(int m=0;m<4;m++) for(int op=0;op<2;op++){
        double t[2][9];
        for(int j=0;j<9;j++) for(int k=0;k<2;k++){
            int fast=(j+k)%2;
            t[fast][j]=fast?bench<New>(groups[m],6,op):bench<Old>(groups[m],6,op);
        }
        for(auto& v:t) std::sort(v,v+9);
        printf("%d %s old %.2f new %.2f ns/record\n",m,op?"replay":"store",t[0][4],t[1][4]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-queue17-") as tmp:
    exe = Path(tmp) / "delta.exe"
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    subprocess.run(["g++", "-std=c++20", "-O3", "-msse4.1", "-Iwork/runtime",
                    "-pipe", "-x", "c++", "-", "-o", str(exe)],
                   input=cpp.encode("ascii"), env=env, check=True)
    subprocess.run([exe], env=env, check=True, timeout=45)
