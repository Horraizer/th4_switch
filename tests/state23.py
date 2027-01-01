"""Differential probe of prepared SyncDeferred and register capture paths."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import state23 as patch

path = "gpu/render_thread.cpp"
src = (Path("work/runtime") / path).read_text("ascii")
d = Path("work/runtime/xdk/d3d8.cpp").read_text("ascii")
q = patch.runtime(path, src, str.replace)
old = patch.runtime(path, q, str.replace, reverse=True)
assert old != q and patch.runtime(path, old, str.replace) == patch.runtime(path, q, str.replace) == q
assert patch.runtime("other", old, str.replace) == old
for bad in (old.replace(patch.HEAD, ""), q.replace("xor23(48)", "xor23(32)"), q + patch.HEAD):
    try:
        patch.runtime(path, bad, str.replace)
    except ValueError:
        continue
    raise AssertionError("Changed comparison accepted")


def part(src,a,b):
    x=src.index(a)
    return src[x:src.index(b,x)]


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

prior = part(old, patch.HEAD, "// One nonzero byte").replace("Same(", "PriorSame(")
cpp = r"""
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
""" + prior + "\n#define __SWITCH__\n" + probe("Before", old).replace(
    "Same(", "PriorSame(") + probe("After", q) + r"""
#undef __SWITCH__

using B = uint8_t;
void bounds(){
    auto safe=[](){
        auto p=(B*)VirtualAlloc(nullptr,8192,MEM_RESERVE,PAGE_NOACCESS);
        assert(p && VirtualAlloc(p,4096,MEM_COMMIT,PAGE_READWRITE));
        return p+4096;
    };
    B *x=safe(), *y=safe();
    for(size_t n:{1,4,8,15,16,23,24,25,63,64,65,152,256,512}){
        for(int k=0;k<16;k++){
            B *a=x-n-k, *b=y-n-((3*k)&15);
            memset(a,0xa5,n);memset(b,0xa5,n);
            a[-1]=1;b[-1]=2;
            if(k){a[n]=3;b[n]=4;}
            assert(PriorSame(a,b,n) && Same(a,b,n) && Same(a,a,n));
            for(size_t i=0;i<n;i++)for(int bit=1;bit<256;bit*=2){
                b[i]^=bit;
                assert(!Same(a,b,n) && !PriorSame(a,b,n));
                b[i]^=bit;
            }
            memset(a-1,0,n+1);
            assert(Same(a,a-1,n));
            a[-1]=1;
            assert(!Same(a,a-1,n));
        }
    }
    assert(VirtualFree(x-4096,0,MEM_RELEASE) && VirtualFree(y-4096,0,MEM_RELEASE));
}
void reset(){
    g_state=State{};g_track_state=false;CleanState();
    memset(kernel::mem,0,sizeof(kernel::mem));
    g_state.streams[0]={256,24};
    g_state.rt.header=128;g_state.zs.header=192;g_state.textures[0]=320;
    W32(128,0x50000);W32(192,0x50000);W32(320,0x40000);
}
void mutate(unsigned i,unsigned mode){
    if(mode==1 || (mode==2 && i%4==0) || mode>=4)
        W32(kTextureState+4*((i/4%4)*32+i%22),i);
    if(mode==2 && i%100==0) W32(kRenderState+4*(92+i/100%44),i);
    if(mode==3){
        for(unsigned j=0;j<4;j++) W32(kTextureState+4*(j*32+i%22),i);
        W32(kRenderState+4*(92+i%44),i);
    }
    if(mode>=4){
        for(unsigned j=0;j<4;j++){
            unsigned n=32*j+80;
            TouchSimple(g_state,n);
            if(mode==5)g_state.simple[n]=i;
        }
        TouchState(g_state,&g_state.vsc[0],64);
        if(mode==5)g_state.vsc[0][0]=float(i);
    }
    SyncDeferred();
}
void check(){
    reset();Before a;After b;
    auto verify=[&](const State& s){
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
    mutate(0,0);verify(g_state);
    constexpr size_t first=offsetof(State,rs), end=offsetof(State,textures);
    static_assert(end-first==1176);
    for(size_t i=first;i<end;i++){
        auto& v=reinterpret_cast<B*>(&g_state)[i];
        v^=0x81;verify(g_state);verify(g_state);
        v^=0x81;verify(g_state);
    }
    State other;
    for(unsigned i=1;i<=12000;i++){
        mutate(i,i%6);
        g_state.rs[i%92]^=i;
        g_state.tss[i%4][22+i%10]^=i;
        g_state.vs_handle+=i;
        if(i%11==0)TouchAllState();
        verify(g_state);
        if(i%53==0){other.rs[0]++;verify(other);verify(g_state);}
    }
    puts("PASS bounds, 1176 unmarked bytes, repetitions, dirty blocks, fallback, packets");
}
template<class T> double bench(unsigned mode,size_t& sum){
    reset();T p;
    p.b.bytes.reserve(4096);p.b.cmds.reserve(4);
    mutate(0,0);p.send(g_state);
    sum=0;
    auto t=Clock::now();
    for(unsigned i=1;i<=200000;i++){
        mutate(i,mode);p.send(g_state);
        sum+=p.b.bytes.size();
    }
    return Ns(t)/2e5;
}
int main(){
    bounds();check();
    for(unsigned m=0;m<6;m++){
        double ns[2][9];
        for(int k=0;k<9;k++){
            size_t x,y;double a,b;
            if(k&1){b=bench<After>(m,y);a=bench<Before>(m,x);}
            else {a=bench<Before>(m,x);b=bench<After>(m,y);}
            assert(x==y && x);
            ns[0][k]=a;ns[1][k]=b;
        }
        for(auto& row:ns)std::sort(row,row+9);
        printf("mode %u prior %.2f current %.2f ns/sync+send median\n",m,ns[0][4],ns[1][4]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-state23-") as tmp:
    env = dict(os.environ, TEMP=tmp, TMP=tmp, TMPDIR=tmp)
    exe = Path(tmp, "state23.exe")
    subprocess.run(["g++", "-std=c++20", "-O2", "-msse4.1", "-fno-strict-aliasing",
                    "-Iwork/runtime", "-pipe", "-x", "c++", "-", "-o", exe],
                   input=cpp.encode("ascii"), env=env, check=True)
    out = subprocess.check_output([exe], text=True, env=env, timeout=35)
    assert out.startswith("PASS ") and out.count("median") == 6
    print(out, end="")
