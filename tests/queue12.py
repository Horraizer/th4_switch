"""Differential SyncDeferred and SendState probe using the actual prepared functions."""
from pathlib import Path
import os, subprocess, sys, tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import queue12 as patch

def part(src, start, end):
    i = src.index(start)
    return src[i:src.index(end, i)]

q = Path("work/runtime/gpu/render_thread.cpp").read_text("ascii")
d = Path("work/runtime/xdk/d3d8.cpp").read_text("ascii")
old = q
for a,b in ((patch.NEW_TAIL,patch.OLD_TAIL),(patch.NEW_STORE,patch.OLD_STORE),(patch.NEW_BLOCK,patch.OLD_BLOCK)):
    assert old.count(a)==1
    old = old.replace(a,b)
assert patch.runtime("gpu/render_thread.cpp",old,str.replace)==q
# The 0.22 removal path also calls StoreDelta. The pre-0.12 reference
# has only Delta, and the guard above this write proved a nonzero -> zero
# transition. Route it through that original serializer on the old side.
remove = "StoreDelta(&dst[i], &src[i], sizeof(src[i]));"
assert old.count(remove) == old.count("StoreDelta(") == 1
old = old.replace(remove, remove.replace("StoreDelta(", "Delta("))

def probe(tag, src):
    return "struct "+tag+r""" {
    State sent_;
    Batch b, *cur_=&b;
    unsigned ring_=1;
    uint64_t sends_=0, groups_read_[5]{};
    std::vector<Range> ranges_=StateRanges(), pieces_;
    std::vector<uint32_t> piece_at_;
""" + part(src,"    bool previous_device_", "    void TrackDraw(") + part(
    src,"    void Snapshot(", "    // a snapshot in the batch") + part(
    src,"    bool compact_streams_", "    // the render thread: the copy") + part(
    src,"    void Delta(", "    // what changed since") + part(
    src,"    void SendState(", "    // resources by guest header") + """
    void send(const State& s){
        b.bytes.clear(); b.cmds.clear(); b.cmds.push_back(Cmd{Op::Draw});
        SendState(s);
    }
};
"""

cpp=r"""
#define NOMINMAX
#include <windows.h>
#include "gpu/vertex.h"
#include <bit>
#include "gpu/geometry08.h"
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <smmintrin.h>
using namespace gpu;
namespace logx { constexpr bool kVerbose=false; }
#define LOGI(...) ((void)0)
constexpr uint32_t kRenderState=0x123020,kTextureState=0x122E20,kStageStates=32;
namespace kernel {
uint8_t mem[0x124000]{};
void* HostPtr(uint32_t a){assert(a<sizeof(mem));return mem+a;}
void W32(uint32_t a,uint32_t v){std::memcpy(HostPtr(a),&v,4);}
}
using kernel::HostPtr;
using kernel::W32;
State g_state;
namespace d3d {gpu::State& State(){return g_state;}}
""" + part(d,"void SyncDeferred()", "float ZScale(") + part(
    q,"constexpr uint32_t kHeaderBytes", "// the recording's own timing") + """
#define __SWITCH__
""" + probe("Before",old) + probe("After",q) + r"""
#undef __SWITCH__
void reset(){
    g_track_state=false; CleanState();
    g_state=State{}; memset(kernel::mem,0,sizeof(kernel::mem));
    g_state.rt.header=128; g_state.zs.header=192;
    g_state.streams[0]={256,24}; g_state.textures[0]=320;
    W32(128,0x50000); W32(192,0x50000); W32(320,0x40000);
}
void mutate(unsigned i,unsigned mode){
    if(mode==1 || (mode==2 && i%4==0))
        W32(kTextureState+4*((i/4%4)*32+i%22),i);
    if(mode==2 && i%100==0) W32(kRenderState+4*(92+i/100%44),i);
    if(mode==3) {
        for(unsigned j=0;j<4;j++) W32(kTextureState+4*(j*32+i%22),i);
        W32(kRenderState+4*(92+i%44),i);
    }
}
void check(){
    reset();
    Before a; After b;
    auto verify=[&](const State& s){
        a.send(s); b.send(s);
        assert(a.b.bytes==b.b.bytes && a.b.cmds.size()==b.b.cmds.size());
        const auto& x=a.b.cmds.back(); const auto& y=b.b.cmds.back();
        assert(x.op==y.op && x.size==y.size && x.data==y.data && x.a==y.a && x.b==y.b && x.c==y.c && x.d==y.d);
        for(auto r:b.ranges_)
            assert(!memcmp((const uint8_t*)&s+r.off,(const uint8_t*)&b.sent_+r.off,r.len));
    };
    SyncDeferred(); verify(g_state);
    auto first=offsetof(State,rs),end=offsetof(State,textures);
    assert(end-first==1176);
    for(size_t j=first;j<end;j++){
        auto& v=reinterpret_cast<uint8_t*>(&g_state)[j];
        v^=0x80; verify(g_state); verify(g_state);
        v^=0x80; verify(g_state);
    }
    State other;
    for(unsigned i=1;i<=24000;i++){
        mutate(i,(i/300)%4);
        g_state.rs[i%92]^=i;
        g_state.tss[i%4][22+i%10]^=i;
        if(i%7==0) g_state.rt.size++;
        if(i%13==0) g_state.streams[0].stride^=4;
        if(i%31==0) g_state.textures[1]^=320;
        if(i%29==0) W32(324,i);
        if(i%47==0) g_state.vs_handle++;
        SyncDeferred(); verify(g_state);
        if(i%53==0){other.rs[0]++;verify(other); verify(g_state);}
    }
    puts("PASS all 1176 unmarked bytes, repeated, mixed, changing, fallback and packet equality");
}
template<class T> double bench(unsigned mode,size_t& sum){
    reset(); T p;
    p.b.bytes.reserve(4096); p.b.cmds.reserve(4);
    SyncDeferred(); p.send(g_state);
    sum=0;
    auto start=Clock::now();
    for(unsigned i=1;i<=200000;i++){
        mutate(i,mode); SyncDeferred(); p.send(g_state);
        sum+=p.b.bytes.size();
    }
    return Ns(start)/2e5;
}
int main(){
    check();
    for(unsigned m=0;m<4;m++) for(int k=0;k<6;k++){
        size_t x,y; double a,b;
        if(k&1){b=bench<After>(m,y); a=bench<Before>(m,x);}
        else {a=bench<Before>(m,x); b=bench<After>(m,y);}
        assert(x==y && x);
        printf("mode %u old %.1f new %.1f ns/sync+state, %zu bytes\n",m,a,b,x);
    }
}
"""
Path("build").mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(prefix="queue12-",dir="build") as tmp:
    root=Path(tmp).resolve()
    env=dict(os.environ,TEMP=str(root),TMP=str(root),TMPDIR=str(root))
    exe=root/"check.exe"
    subprocess.run(["g++","-std=c++20","-O2","-msse4.1","-Iwork/runtime",
                    "-x","c++","-","-o",str(exe)],input=cpp.encode("ascii"),check=True,env=env)
    subprocess.run([exe],check=True,env=env,cwd=root,timeout=35)
