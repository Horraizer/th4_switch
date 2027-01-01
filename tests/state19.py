"""Compare the prepared DrawLists, SendState and header snapshots, byte for byte."""
from pathlib import Path
import os, subprocess, sys, tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import state19

path = "gpu/render_thread.cpp"
q = (Path("work/runtime") / path).read_text("ascii")
old = state19.runtime(path, q, str.replace, True)
assert old != q and state19.runtime(path, old, str.replace) == state19.runtime(path, q, str.replace) == q
assert state19.runtime("other", old, str.replace) == old
try:
    state19.runtime(path, old.replace(state19.RULE, "false"), str.replace)
except ValueError:
    pass
else:
    raise AssertionError("missing triangle rule")


def part(src, a, b):
    i = src.index(a)
    return src[i:src.index(b, i)]


def probe(tag, src):
    lists = part(src, "    struct QuadResources {", "#ifndef __SWITCH__\n    // Silent PC")
    return "struct " + tag + r""" {
    State sent_;
    Batch b,*cur_=&b;
    unsigned ring_=1, perf_draws_=0, perf_copied_=0, perf_copied_bytes_=0, perf_capture_ns_=0;
    uint64_t sends_=0,groups_read_[5]{};
    std::vector<Range> ranges_=StateRanges(),pieces_;
    std::vector<uint32_t> piece_at_;
    bool audit_enabled_=false;
    static constexpr bool audit_state_=false;
    mutable uint64_t audit_checked_=0, audit_saved_=0;
    void TrackDraw(const State&){}
    static void RequireQuad(bool ok,const char*){assert(ok);}
""" + part(src,"    bool previous_device_","    void TrackDraw(") + part(
    src,"    uint32_t Put(const void*","    void ReadBack(") + part(
    src,"    void Snapshot(","    // a snapshot in the batch") + "\n#ifndef __SWITCH__\n#define AUDIT_HOST\n#define __SWITCH__\n#endif\n" + part(
    src,"    bool compact_streams_", "    // the render thread: the copy") + part(
    src,"    void Delta(", "    // what changed since") + part(
    src,"    void SendState(", "    // resources by guest header") + "\n#ifdef AUDIT_HOST\n#undef __SWITCH__\n#undef AUDIT_HOST\n#endif\n" + lists.replace(
    " override {"," {") + r"""
    unsigned audited=0;
    void RememberQuad(const State& s,unsigned,unsigned,const void*,const QuadResources& r) {
        if(!audit_enabled_)return;
        ++audited;
        QuadResources ref;
        CaptureQuadResources(s,ref);
        assert(!memcmp(ref.rec,r.rec,sizeof(r.rec)) && ref.epoch==r.epoch && ref.feedback==r.feedback);
    }
    void clear(){b.cmds.clear(); b.bytes.clear();}
};
"""


cpp = r"""
#include "gpu/vertex.h"
#include "gpu/geometry08.h"
#include <algorithm>
#include <atomic>
#include <bit>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <chrono>
#include <smmintrin.h>
using namespace gpu;
State s;
namespace d3d {gpu::State& State(){return s;}}
namespace kernel {
uint32_t ram[2048];
void* HostPtr(uint32_t addr){return (uint8_t*)ram+addr;}
}
namespace mem {uint32_t VirtualFromPhysical(uint32_t v){return v;}}
std::atomic<bool> g_draw_copy{true};
static uint64_t epoch=1;
uint64_t DirtyEpochNow(){return epoch;}
using Stamp=unsigned;
Stamp StampNow(){return 0;}
unsigned StampNs(Stamp){return 0;}
""" + part(q, "constexpr uint32_t kHeaderBytes","// the recording's own timing") + probe(
    "Before",old) + probe("After",q) + "\n#define __SWITCH__\n" + probe(
    "OldRelease",old) + probe("NewRelease",q) + "\n#undef __SWITCH__\n" + r"""
static uint32_t vertices[1024]{};
static void reset(){
    s=State{}; CleanState(); g_native_polygons=true;
    s.rt={64,4096}; s.zs={96,8192}; s.textures[0]=128;
    for(unsigned h:{64u,96u,128u,160u,192u}){
        kernel::ram[h/4]=h<128?0x50000:0x40000;
        kernel::ram[h/4+1]=h;
    }
}
template<class A,class B> static void check(bool audit){
    reset(); A a; B b;
    a.audit_enabled_=b.audit_enabled_=audit;
    auto step=[&](unsigned stride,unsigned prim){
        s.streams[0]={0,stride};
        s.vs_handle=stride==16?0x42:stride==24?0x142:0x144;
        for(auto& v:vertices)++v;
        assert(a.DrawLists(s,prim,prim==5?3:4,vertices));
        assert(b.DrawLists(s,prim,prim==5?3:4,vertices));
        assert(a.b.bytes==b.b.bytes && a.b.cmds.size()==b.b.cmds.size());
        assert(a.quad_merges_==b.quad_merges_ && a.sends_==b.sends_);
        for(size_t j=0;j<a.b.cmds.size();++j){
            const auto& x=a.b.cmds[j]; const auto& y=b.b.cmds[j];
            assert(x.op==y.op && x.a==y.a && x.b==y.b && x.c==y.c && x.d==y.d &&
                   x.size==y.size && x.data==y.data);
        }
    };
    step(24,5);step(24,5);step(28,5);step(16,5);
    assert(!b.quad_merges_ && b.sends_==4);
    step(16,5); assert(b.quad_merges_==1);
    step(28,8);step(28,8);assert(b.quad_merges_==2);
    // Consecutive quads can merge only if all deferred words match.
    auto* rs=reinterpret_cast<uint8_t*>(&s)+offsetof(State,rs);
    static_assert(offsetof(State,textures)-offsetof(State,rs)==1176);
    for(unsigned i=0;i<1176;i++){
        if(!(i%32)) {a.clear(); b.clear(); step(24,8);}
        auto n=b.sends_;
        rs[i]^=uint8_t(1u<<(i&7));
        step(24,8); assert(b.sends_==n+1);
        step(24,8); assert(b.sends_==n+1);
    }
    for(unsigned i=0;i<12000;i++){
        if(i%31==0){a.clear();b.clear();}
        if(i%11==0)++epoch;
        if(i%13==0)++s.rs[92];
        if(i%17==0)s.palettes[2]^=192;
        if(i%19==0)s.textures[1]^=160;
        if(i%7==0)kernel::ram[33]=i%21?i:s.rt.data;
        if(i%5==0)++kernel::ram[20];
        step(i%9<3?16:i%9<6?24:28,i%7<5?5:8);
    }
    assert(a.audited==b.audited && b.audited==(audit?b.quad_lists_:0u));
    s.simple[kMCountEnable>>2]=1;
    assert(!b.DrawLists(s,5,3,vertices));
}
template<class T> double bench(unsigned stride,unsigned prim,size_t& sum){
    reset(); T p;
    p.b.bytes.reserve(65536);p.b.cmds.reserve(256);
    s.streams[0]={0,stride};s.vs_handle=stride==16?0x42:stride==24?0x142:0x144;
    sum=0;
    auto t=Clock::now();
    for(unsigned i=0;i<100000;++i){
        if(!(i%64))p.clear();
        if(!(i%13))++kernel::ram[33];
        assert(p.DrawLists(s,prim,prim==5?3:4,vertices));
        sum+=p.b.bytes.size()+p.b.cmds.size();
    }
    return Ns(t)/1e5;
}
int main(){
    check<Before,After>(false);check<Before,After>(true);check<OldRelease,NewRelease>(false);
    puts("PASS ordered commands, state bytes, mutations, feedback, audit and merge transitions");
    for(unsigned prim:{5u,8u})for(unsigned stride:{16u,24u,28u}){
        double t[2][5];size_t sums[2]{};
        for(unsigned i=0;i<5;i++)for(unsigned j=0;j<2;j++){
            unsigned k=j^(i&1);
            t[k][i]=k?bench<NewRelease>(stride,prim,sums[k]):bench<OldRelease>(stride,prim,sums[k]);
        }
        for(auto& r:t)std::sort(r,r+5);
        assert(sums[0] && sums[0]==sums[1]);
        printf("prim=%u stride=%u %.2f -> %.2f ns/list\n",prim,stride,t[0][2],t[1][2]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-state19-") as tmp:
    exe=Path(tmp)/"check.exe"
    env=dict(os.environ,TEMP=tmp,TMP=tmp,TMPDIR=tmp)
    subprocess.run(["g++","-std=c++20","-O2","-msse4.1","-Iwork/runtime","-x","c++","-","-o",str(exe)],
                   input=cpp.encode("ascii"),env=env,check=True)
    subprocess.run([exe],cwd=tmp,env=env,check=True,timeout=30)
