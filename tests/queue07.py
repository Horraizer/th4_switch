"""Check real SendState output against pre-07 snapshots and measure host CPU."""
from pathlib import Path
import os, subprocess, sys, tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import optimize, particles, headers24

def read(p):
    return p.read_text("utf-8-sig")

def edit(text, old, new):
    assert old in text
    return text.replace(old, new)

name = "gpu/render_thread.cpp"
old = optimize.queue(particles.overlay(name, read(Path("refs/fnr/sdk/runtime") / name), edit, read), edit)
q = read(Path("work/runtime") / name)

def part(a, b, src=q):
    i = src.index(a)
    return src[i:src.index(b, i)]

def probe(tag, src):
    send = part("    void SendState(", "    // resources by guest header", q if src is old else src)
    if src is old:
        for before,after in headers24.OPS[1:]:
            assert send.count(after)==1
            send = send.replace(after,before)
        # Pre-07 Delta also compares the changed pieces before storing them.
        assert "StoreDelta(" in send and "StoreDelta(" not in old
        send = send.replace("StoreDelta(", "Delta(")
    return "struct " + tag + r""" {
    State sent_;
    Batch b, *cur_=&b;
    unsigned ring_=1;
    uint64_t sends_=0, groups_read_[5]{};
    std::vector<Range> ranges_=StateRanges(), pieces_;
    std::vector<uint32_t> piece_at_;
    void init(){
""" + part("        const size_t bits = std::size(g_state_dirty)", "        size_t covered") + """
    }
""" + part("    bool previous_device_", "    void TrackDraw(") + part(
    "    void Snapshot(", "    // a snapshot in the batch", src) + part(
    "    bool compact_streams_", "    // the render thread: the copy", src) + part(
    "    void Delta(", "    // what changed since", src) + send + "};\n"

assert "HeaderWords ReadHeader(" in q
preamble = r"""
#define NOMINMAX
#include <windows.h>
#include "gpu/vertex.h"
#include <bit>
#include "gpu/geometry08.h"
#include <cassert>
#include <cstdio>
#include <cstring>
#include <chrono>
#include <smmintrin.h>
using namespace gpu;
State s;
namespace d3d { gpu::State& State(){return s;} }
""" + part("static inline constexpr uint32_t thps_va(", "#define X86_MEM8",
           read(Path("work/runtime/cpu/x86_ops.h"))) + """
namespace kernel {
    uint8_t* ram;
    void* HostPtr(uint32_t a){return ram+(thps_va(a)&0x7fffffff);}
    uint32_t R32(uint32_t a){uint32_t x; memcpy(&x,HostPtr(a),4); return x;}
    void W32(uint32_t a,uint32_t x){memcpy(HostPtr(a),&x,4);}
}
""" + part("constexpr uint32_t kHeaderBytes", "// the recording's own timing") + """
#define __SWITCH__
"""
cpp = preamble + probe("Before",old) + probe("After",q) + r"""
#undef __SWITCH__
using kernel::W32;
void check() {
    Before a; After b;
    a.init(); b.init();
    for(unsigned type=0;type<8;type++){
        unsigned len=type<2 || type==3 ? 12:20;
        for(unsigned h:{0u,37u,4096-len}){
            if(h) W32(h,0xabc80001|(type<<16));
            uint8_t x[24],y[24];
            memset(y,0x5a,24);
            a.Snapshot(h,x); b.Snapshot(h,y);
            assert(!memcmp(x,y,24));
        }
    }
    for(unsigned n=1;n<=128;n++) for(unsigned i=0;i<n;i++) {
        uint8_t v[128]{};
        v[i]=1;
        auto delta=[&](auto& p){
            p.b.bytes.clear();
            memset(p.sent_.simple.data(),0,n);
            p.Delta(p.sent_.simple.data(),v,n);
            p.Delta(p.sent_.simple.data(),v,n);
            assert(p.b.bytes.size()==n+8);
            memset(p.sent_.simple.data(),0,n);
        };
        delta(a); delta(b);
        assert(a.b.bytes==b.b.bytes);
    }
    for(unsigned i=1;i<=30000;i++){
        const unsigned h=128+32*(i%23);
        W32(h,((i%8)<<16)|i);
        W32(h+4,i*57);
        s.textures[0]=h;
        s.textures[1]=i%7 ? (i%2 ? 0x08000063u : 0xf0000063u) : 0;
        s.textures[3]=i%8 ? 1801 : h;
        s.palettes[2]=i%9 ? 1220 : 0;
        s.streams[0]={i%13 ? 1500u : 0u, (i%5)*8};
        s.streams[15]={i%17 ? 0u:h,0};
        s.rt.header=2000; s.zs.header=2200;
        W32(99,0x40000); W32(1220,0x30000); W32(1500,0);
        W32(2000,0x50000); W32(2200,0x50000);
        if(i%3==0) kernel::ram[99+(i/3)%20]^=1;
        if(i%5==0) kernel::ram[1500+(i/5)%12]^=1;
        if(i%7==0) kernel::ram[2000+(i/7)%20]^=1;
        s.rs[92]=i%4;
        if(i%2) s.rt.size++;
        if(i%31) s.vs_handle++;
        if(i==29001) a.ring_=b.ring_=0;
        g_track_state=i%41==0;
        auto run=[&](auto& p){
            p.b.cmds.clear(); p.b.bytes.clear();
            if(i%67) p.b.cmds.push_back(Cmd{i%19 ? Op::Draw : Op::Copy});
            if(g_track_state) TouchAllState();
            p.SendState(s);
        };
        run(a); run(b);
        assert(a.b.bytes==b.b.bytes && a.b.cmds.size()==b.b.cmds.size());
        if(!a.b.cmds.empty()){
            auto& x=a.b.cmds.back(); auto& y=b.b.cmds.back();
            assert(x.op==y.op && x.data==y.data && x.size==y.size);
        }
    }
    g_track_state=false;
    puts("PASS all types, guard page, aliases, repoints, refresh and 30000 state sends");
}
template<class T> uint64_t bench(unsigned mode, size_t& sum) {
    T p;
    p.init();
    s=State{};
    s.rt.header=2000; s.zs.header=2200;
    s.streams[0]={1500,24}; s.textures[0]=99;
    W32(99,0x40000); W32(1500,0);
    for(unsigned i=0;i<32;i++) W32(128+i*32,0x40000);
    p.b.bytes.reserve(4096); p.b.cmds.reserve(4);
    sum=0;
    auto t=Clock::now();
    for(unsigned i=0;i<200000;i++){
        if(mode){
            s.textures[0]=128+(i%32)*32;
            s.textures[1]=1801;
            W32(1504,i);
            if(mode==2) {s.rs[92]=i; s.streams[0].stride=24+4*(i&1);}
        }
        p.b.cmds.clear(); p.b.cmds.push_back(Cmd{Op::Draw}); p.b.bytes.clear();
        p.SendState(s);
        sum+=p.b.bytes.size();
    }
    return Ns(t);
}
int main(){
    kernel::ram=static_cast<uint8_t*>(VirtualAlloc(nullptr,8192,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE));
    DWORD prev;
    assert(kernel::ram && VirtualProtect(kernel::ram+4096,4096,PAGE_NOACCESS,&prev));
    memset(kernel::ram,0xc5,4096);
    check();
    for(unsigned m:{0u,1u,2u}) for(int k=0;k<3;k++){
        size_t x,y;
        auto a=bench<Before>(m,x), b=bench<After>(m,y);
        assert(x==y && x);
        printf("mode %u old %.1f new %.1f ns/draw, %zu bytes\n",m,a/2e5,b/2e5,x);
    }
    VirtualFree(kernel::ram,0,MEM_RELEASE);
}
"""
def run(cpp):
    with tempfile.TemporaryDirectory(prefix="th4-queue07-") as tmp:
        exe = Path(tmp)/"check.exe"
        env = dict(os.environ,TMP=tmp,TEMP=tmp,TMPDIR=tmp)
        subprocess.run(["g++","-std=c++20","-O2","-msse4.1","-Iwork/runtime","-x","c++","-","-o",str(exe)],
                       input=cpp.encode("ascii"),env=env,check=True)
        subprocess.run([exe],cwd=tmp,check=True,timeout=30)

if __name__=="__main__":
    run(cpp)
