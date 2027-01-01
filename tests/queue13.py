"""Compare real SendState and Op::State with 0.12. Measure producer time only."""
from pathlib import Path
import os, subprocess, sys, tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0,"tools")
import queue13 as patch
import slots22

def part(src,a,b):
    i=src.index(a)
    return src[i:src.index(b,i)]

cur=Path("work/runtime/gpu/render_thread.cpp").read_text("ascii")
assert cur.count(slots22.NEXT)==1
q=cur.replace(slots22.NEXT,slots22.PRIOR)
assert slots22.runtime("gpu/render_thread.cpp",q,str.replace)==cur
assert q.count(patch.NEW)==1
old=q.replace(patch.NEW,patch.OLD)
assert patch.runtime("gpu/render_thread.cpp",old,str.replace)==q

def probe(tag,src):
    return "struct "+tag+r""" {
    State sent_,state_;
    Batch b,*cur_=&b;
    uint64_t sends_=0,groups_read_[5]{},g_state_generation=1,g_vsc_generation=1;
    std::vector<Range> ranges_=StateRanges(),pieces_;
    std::vector<uint32_t> piece_at_;
    void init(bool ring){
        ring_=ring?0x100000:0;
""" + part(src,"        const size_t bits = std::size(g_state_dirty)", "        size_t covered")+"""
    }
""" + part(src,"    bool previous_device_", "    void TrackDraw(")+part(
    src,"    uint32_t Scratch(", "    // a snapshot in the batch")+part(
    src,"    bool compact_streams_", "    // what changed since")+part(
    src,"    void SendState(", "    // resources by guest header")+part(
    src,"    uint32_t ring_ = 0;", "    // the title's thread")+r"""
    void replay(const Batch& b,const Cmd& c){
""" + part(src,"        const uint8_t* data = b.bytes.data() + c.data;", "            case Op::Lists:")+r"""
            default: assert(false);
        }
    }
    void send(Op prev){
        b.bytes.clear(); b.cmds.clear();
        if(prev!=Op::Flush) b.cmds.push_back(Cmd{prev});
        if(g_track_state) TouchAllState();
        SendState(s);
    }
    void apply(unsigned bank){
        kernel::bank=bank;
        if(!b.cmds.empty() && b.cmds.back().op==Op::State) replay(b,b.cmds.back());
        assert(sent_.textures==s.textures);
        for(int j=0;j<4;j++){
            auto h=s.textures[j],a=state_.textures[j];
            if(!ring_ || !h) assert(h==a);
            else {
                auto rec=ReadHeader(h);
                assert(a-ring_<kHeaderRing && !memcmp(kernel::HostPtr(a),reinterpret_cast<const uint8_t*>(&rec)+4,20));
            }
        }
    }
};
"""

cpp=r"""
#define NOMINMAX
#include <windows.h>
#include "gpu/vertex.h"
#include "gpu/geometry08.h"
#include <bit>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <unordered_map>
#include <chrono>
#include <smmintrin.h>
using namespace gpu;
State s;
namespace d3d {gpu::State& State(){return s;}}
""" + part(Path("work/runtime/cpu/x86_ops.h").read_text("ascii"),
    "static inline constexpr uint32_t thps_va(", "#define X86_MEM8")+r"""
namespace kernel {
unsigned bank=0;
uint8_t guest[1<<20],ring[2][1<<20];
void* HostPtr(uint32_t a){
    auto v=thps_va(a)&0x7fffffff;
    assert(v<(2u<<20));
    return v<sizeof(guest)? guest+v:ring[bank]+(v-sizeof(guest));
}
void W32(uint32_t a,uint32_t v){memcpy(HostPtr(a),&v,4);}
}
""" + part(q,"constexpr uint32_t kHeaderBytes","// the recording's own timing")+"""
#define __SWITCH__
""" + probe("Before",old)+probe("After",q)+probe("Current",cur)+r"""
#undef __SWITCH__
using kernel::W32;
void reset(){
    s=State{}; CleanState(); g_track_state=false;
    for(unsigned h=64;h<=4096;h+=32){W32(h,0x40000);W32(h+4,h);}
}
void check(bool ring){
    reset(); Before a; After b;
    a.init(ring); b.init(ring);
    auto step=[&](Op op,int expect=-1){
        a.send(op); b.send(op);
        a.apply(0); b.apply(1);
        assert(a.state_.textures==b.state_.textures && a.ring_pos_==b.ring_pos_);
        assert(a.g_state_generation==b.g_state_generation);
        assert(a.g_vsc_generation==b.g_vsc_generation);
        assert(a.b.cmds.size()==b.b.cmds.size());
        size_t x=a.b.bytes.size(),y=b.b.bytes.size();
        assert(x==y || x==y+24);
        if(!ring || g_track_state || op==Op::Copy || op==Op::Flush ||
           !(a.sends_%kGroupRefresh)) assert(a.b.bytes==b.b.bytes);
        if(expect>=0) assert(x-y==size_t(ring?expect:0));
    };
    s.textures={64,96,128,160}; step(Op::Flush,0);
    s.textures[0]=192; step(Op::Draw,24);
    step(Op::Draw,0);
    W32(196,0xabcd); step(Op::Draw,0);
    s.textures[1]=0; step(Op::Draw,0);
    s.textures[1]=96; step(Op::Lists,24);
    s.textures[1]=0x08000060; step(Op::Clear,24);
    for(unsigned i=1;i<=60000;i++){
        g_track_state=i%101==0;
        unsigned h=64+32*(i%123);
        W32(h+4,i);
        s.textures[i%4]=i%13 ? h : 0;
        if(i%5==0) s.textures[0]=s.textures[2];
        if(i%7==0) s.rs[92]++;
        if(i%11==0) s.palettes[3]=h;
        if(i%127==0 && ring){
            a.ring_pos_+=kHeaderRing;
            b.ring_pos_+=kHeaderRing;
            step(Op::Copy);
        } else step(i%257?Op::Draw:Op::Flush);
    }
    if(ring) assert(a.ring_pos_>kHeaderRing);
}
void slots(bool ring){
    reset(); After a; Current b;
    a.init(ring); b.init(ring);
    auto step=[&](Op op,int expect=-1){
        a.send(op); b.send(op);
        a.apply(0); b.apply(1); // compare both consumers against current guest bytes
        assert(a.g_vsc_generation==b.g_vsc_generation);
        assert(a.b.cmds.size()==b.b.cmds.size());
        auto& x=a.b.bytes; auto& y=b.b.bytes;
        if(!ring || g_track_state || op==Op::Copy || op==Op::Flush ||
           !(b.sends_%kGroupRefresh)) assert(x==y);
        if(expect>=0) assert(x.size()==y.size()+size_t(ring?expect:0));
    };
    s.textures={64,96,128,160}; step(Op::Flush,0);
    s.textures[0]=192; step(Op::Draw,96);
    s.textures[1]=0; step(Op::Draw,108);
    s.textures[1]=96; step(Op::Clear,96);
    W32(196,0xabcd); s.textures[2]=160; step(Op::Lists,64);
    step(Op::Draw,0);
    s.textures[2]=0x080000a0; step(Op::Draw,96);
    for(unsigned n=0;n<128;n++) for(unsigned m=0;m<256;m++){
        unsigned t=256*n+m;
        g_track_state=t%97==3;
        for(unsigned k=0;k<4;k++){
            unsigned h=64+32*((n+k)%100);
            s.textures[k]=(m&(16<<k)) ? h : 0;
        }
        step(Op::Draw);
        for(unsigned k=0;k<4;k++)
            s.textures[k]=(m&(1<<k)) ? 64+32*((n+k)%100) : 0;
        W32(68+32*((n+t%4)%100),t);
        if(t%131==0 && ring){
            a.ring_pos_+=kHeaderRing; b.ring_pos_+=kHeaderRing;
            step(Op::Copy);
        }else step(t%79 ? Op::Draw : Op::Flush);
    }
    if(ring) assert(b.ring_pos_>kHeaderRing);
}
template<class T> double bench(unsigned mode,size_t& total){
    reset(); T p; p.init(true);
    p.b.cmds.reserve(3); p.b.bytes.reserve(4096);
    s.textures[0]=64;
    if(mode>=2) s.textures[1]=2048;
    s.streams[0]={4096,24}; s.rt.header=3072; s.zs.header=3104;
    p.send(Op::Flush); total=0;
    auto t=Clock::now();
    for(unsigned i=0;i<600000;i++){
        if(mode) s.textures[0]=64+(i%32)*32;
        if(mode==3) s.textures[1]=(i&1)?2048:0;
        W32(4100,i);
        p.send(Op::Draw);
        total+=p.b.bytes.size();
    }
    return Ns(t)/6e5;
}
int main(){
    check(false);check(true);
    slots(false);slots(true);
    puts("PASS 22 all texture masks, pointer reuse, null revival, ring wrap and barriers");
    puts("PASS full replay, generations, alias, mutation, null, rebind, refresh, wrap and no ring");
    for(unsigned m=0;m<4;m++) for(int k=0;k<6;k++){
        double a,b; size_t x,y;
        if(k&1){b=bench<After>(m,y);a=bench<Before>(m,x);}
        else {a=bench<Before>(m,x);b=bench<After>(m,y);}
        assert(m?x>y:x==y);
        size_t z; double c=bench<Current>(m,z);
        assert(m<2?z==y:z<y);
        printf("%u %.1f %.1f %.1f ns/send %zu -> %zu -> %zu bytes\n",m,a,b,c,x,y,z);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-queue13-") as tmp:
    exe=Path(tmp)/"check.exe"
    env=dict(os.environ,TEMP=tmp,TMP=tmp,TMPDIR=tmp)
    subprocess.run(["g++","-std=c++20","-O2","-msse4.1","-Iwork/runtime","-x","c++","-","-o",str(exe)],
                   input=cpp.encode("ascii"),env=env,check=True)
    subprocess.run([exe],cwd=tmp,env=env,check=True,timeout=70)
