"""Real SendState differential, all PSC dirty masks and fallback packet paths."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import state26 as patch

path = "gpu/render_thread.cpp"
q = (Path("work/runtime") / path).read_text("ascii")
d = Path("work/runtime/xdk/d3d8.cpp").read_text("ascii")
new = patch.runtime(path, q, str.replace)
old = patch.runtime(path, new, str.replace, reverse=True)
assert old != new and patch.runtime(path, old, str.replace) == patch.runtime(path, new, str.replace) == new
assert patch.runtime("other", old, str.replace) == old
for a, b in patch.OPS:
    try:
        patch.runtime(path, new.replace(b, a), str.replace)
    except ValueError:
        continue
    raise AssertionError("Partial patch accepted")
assert "gpu::TouchState(g_state, g_state.psc.data(), bytes);" in d
assert "gpu::TouchState(g_state, &g_state.psc, sizeof(g_state.psc));" in d
assert "std::construct_at(&g_state);\n    gpu::TouchAllState();" in d


def part(src, a, b):
    i = src.index(a)
    return src[i:src.index(b, i)]


def probe(tag, src):
    return "struct " + tag + r""" {
    State sent_;
    Batch b, *cur_=&b;
    unsigned ring_=1;
    uint64_t sends_=0, groups_read_[5]{};
    std::vector<Range> ranges_=StateRanges(), pieces_;
    std::vector<uint32_t> piece_at_;
    void init(){
""" + part(src, "        const size_t bits = std::size(g_state_dirty)", "        size_t covered") + """
    }
""" + part(src, "    bool previous_device_", "    void TrackDraw(") + part(
    src, "    void Snapshot(", "    // a snapshot in the batch") + part(
    src, "    bool compact_streams_", "    // the render thread: the copy") + part(
    src, "    void Delta(", "    // what changed since") + part(
    src, "    void SendState(", "    // resources by guest header") + r"""
    void send(const State& s){
        b.bytes.clear(); b.cmds.clear(); b.cmds.push_back(Cmd{Op::Draw});
        SendState(s);
    }
    size_t scan(){
        size_t total=0;
        VisitRanges(g_state,[&](size_t,size_t len){total+=len;return true;});
        return total;
    }
};
"""


# Verify that the checks catch an unsafe prefix optimization.
broken = new.replace("visit(Off, 64) && visit(Off + 64, 64)", "visit(Off, 64)")
assert broken != new
cpp = r"""
#include "gpu/vertex.h"
#include <bit>
#include "gpu/geometry08.h"
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <smmintrin.h>
using namespace gpu;
namespace kernel {
uint8_t mem[1024]{};
void* HostPtr(uint32_t addr){assert(addr+20<sizeof mem);return mem+addr;}
}
State g_state;
namespace d3d {gpu::State& State(){return g_state;}}
""" + part(q, "constexpr uint32_t kHeaderBytes", "// the recording's own timing") + """
#define __SWITCH__
""" + probe("Before", old) + probe("After", new) + probe("Broken", broken) + r"""
#undef __SWITCH__
using B=uint8_t;
using U=uint32_t;
constexpr size_t psc=offsetof(State,psc);
void reset(){
    g_state=State{};g_track_state=false;CleanState();
    g_state.streams[0]={128,24};
    g_state.textures[0]=192;
    g_state.rt.header=256;
    g_state.zs.header=320;
}
void mutate(U i,U mode){
    if(!mode)return;
    if(mode==1 || mode==6){
        g_state.rs[i%166]^=i;
        g_state.tss[i%4][i%32]^=i;
        g_state.base_vertex++;
    }
    if(mode==2 || mode==4 || mode==5){
        for(U j=0;j<4;j++){
            TouchSimple(g_state,32*j+80);
            if(mode!=5)g_state.simple[32*j+80]=i+j;
        }
    }
    if(mode==3 || mode==4 || mode==6){
        TouchState(g_state,g_state.psc.data(),64);
        g_state.psc[0][1]=float(i);
    }
    if(mode==7 || mode==6){
        TouchVsc(g_state,0,16);
        for(U j=0;j<16;j++)g_state.vsc[j][0]=float(i);
    }
}
void verify(){
    reset();Before a;After b;
    a.init();b.init();
    auto check=[&](const State& s){
        uint64_t dirty[std::size(g_state_dirty)];
        std::memcpy(dirty,g_state_dirty,sizeof dirty);
        a.send(s);
        std::memcpy(g_state_dirty,dirty,sizeof dirty);
        b.send(s);
        assert(a.b.bytes==b.b.bytes && a.b.cmds.size()==b.b.cmds.size());
        auto& x=a.b.cmds.back();auto& y=b.b.cmds.back();
        assert(x.op==y.op && x.a==y.a && x.b==y.b && x.c==y.c && x.d==y.d);
        assert(x.data==y.data && x.size==y.size);
        for(auto r:b.ranges_){
            assert(!memcmp((const B*)&s+r.off,(const B*)&b.sent_+r.off,r.len));
            assert(!memcmp((const B*)&s+r.off,(const B*)&a.sent_+r.off,r.len));
        }
    };
    check(g_state);
    auto p=reinterpret_cast<B*>(&g_state)+psc;
    Broken bad;
    bad.init();bad.send(g_state);
    // Byte 70 is in dirty block 1 but in the second wire piece.
    p[70]^=1;TouchState(g_state,p,64);
    bad.send(g_state);
    assert(bad.b.bytes.empty() && p[70]!=reinterpret_cast<const B*>(&bad.sent_)[psc+70]);
    p[70]^=1;
    for(U mask=0;mask<512;mask++){
        for(U i=0;i<512;i++)if(mask & (1u<<((i+psc%64)/64))){
            p[i]^=0x81;
            TouchState(g_state,p+i,1);
        }
        assert(a.scan()==b.scan()+(mask==3?384:0));
        check(g_state);check(g_state);
    }
    // A single byte anywhere in either affected wire piece can change.
    for(U i=0;i<128;i++){
        TouchState(g_state,p,64);
        p[i]^=0x40;TouchState(g_state,p+i,1);
        check(g_state);
    }
    // A mark in block 2 cancels the short path, even with bits 0 and 1.
    TouchState(g_state,p,64);
    p[128]^=1;TouchState(g_state,p+128,1);
    assert(a.scan()==b.scan());
    check(g_state);
    State other;
    for(U i=1;i<=8000;i++){
        mutate(i,i%8);
        g_state.rs[i%92]^=i;g_state.vs_handle++;
        kernel::mem[192+4]^=1;
        if(i%31==0)TouchAllState();
        g_track_state=i%47==0;
        if(g_track_state)TouchAllState();
        check(g_state);
        g_track_state=false;
        if(i%53==0){
            other.vattr[15][3]+=1;other.psc[15][3]+=3;
            check(other);check(g_state);
        }
    }
    puts("PASS 512 masks, single bytes, ordered packets, unmarked registers, fallback and tracked sends");
}
template<class T> double bench(U mode,size_t& sum){
    reset();T p;p.init();
    p.b.bytes.reserve(4096);p.b.cmds.reserve(4);
    p.send(g_state);sum=0;
    constexpr U n=120000;
    auto t=Clock::now();
    for(U i=1;i<=n;i++){
        mutate(i,mode);p.send(g_state);
        sum+=p.b.bytes.size();
    }
    return double(Ns(t))/n;
}
int main(){
    verify();
    for(U m=0;m<8;m++){
        double ns[2][9];
        for(U r=0;r<9;r++){
            size_t x,y;
            for(U side:{r&1,1-(r&1)})
                ns[side][r]=side?bench<After>(m,y):bench<Before>(m,x);
            assert(x==y && x);
        }
        for(auto& row:ns)std::sort(row,row+9);
        printf("mode %u old %.2f new %.2f ns/send\n",m,ns[0][4],ns[1][4]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-state26-") as tmp:
    env = dict(os.environ, TEMP=tmp, TMP=tmp, TMPDIR=tmp)
    exe = Path(tmp, "state26.exe")
    subprocess.run(["g++", "-std=c++20", "-O2", "-msse4.1", "-fno-strict-aliasing",
                    "-Iwork/runtime", "-pipe", "-x", "c++", "-", "-o", exe],
                   input=cpp.encode("ascii"), env=env, check=True)
    out = subprocess.check_output([exe], text=True, env=env, timeout=40)
    assert out.startswith("PASS 512 ") and out.count("ns/send") == 8
    print(out, end="")
