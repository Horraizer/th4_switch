"""Compare 0.10 and 0.11 plain state capture on the actual queue snippets."""
import os, subprocess, sys, tempfile
from pathlib import Path

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import queue11 as patch
import queue12 as latest

q = Path("work/runtime/gpu/render_thread.cpp").read_text("ascii")
active = patch.NEW.replace(latest.OLD_BLOCK, latest.NEW_BLOCK)
assert active != patch.NEW and q.count(active) == 1 and patch.HELPER in q

def part(a, b):
    i = q.index(a)
    return q[i:q.index(b, i)]

body = part("            VisitRanges(s, [&](size_t off, size_t len) {",
            "#ifndef __SWITCH__\n            if (audit_state_) for")
assert body.count(active) == 1
cpp = r"""
#include "gpu/state.h"
#include <bit>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <smmintrin.h>
using namespace gpu;
State device;
namespace d3d { gpu::State& State(){return device;} }
""" + part("// grows without zeroing", "constexpr size_t kHeaderCount") + part(
    "struct Range {", "// the recording's own timing") + r"""
struct Probe {
    State sent_;
    struct Batch { std::vector<uint8_t,NoInit<uint8_t>> bytes; } b, *cur_=&b;
    std::vector<Range> ranges_=StateRanges();
    static constexpr bool audit_state_=false;
    mutable uint64_t audit_checked_=0,audit_saved_=0;
""" + part("    bool previous_device_", "    void TrackDraw(") + part(
    "    void Delta(", "    // what changed since") + r"""
    template<bool fast> void send(const State& s){
        b.bytes.clear();
        auto sent=reinterpret_cast<const uint8_t*>(&sent_);
        auto now=reinterpret_cast<const uint8_t*>(&s);
        if constexpr(fast){
""" + body + "        }else{\n" + body.replace(active,patch.OLD) + r"""
        }
    }
};
void check(){
    uint8_t x[513]{},y[514]{};
    auto mask=[&](){return Changed512(x+1,y+2);};
    assert(mask()==0);
    for(unsigned i=0;i<4096;i++){
        y[2+i/8]=1u<<(i%8);
        auto m=mask();
        assert(m && !(m & ~(255ull<<(8*(i/512)))));
        y[2+i/8]=0;
    }
    Probe a,b;
    auto verify=[&](const State& s){
        a.send<false>(s); b.send<true>(s);
        assert(a.b.bytes==b.b.bytes);
        for(auto r:b.ranges_)
            assert(!memcmp((uint8_t*)&s+r.off,(uint8_t*)&b.sent_+r.off,r.len));
        CleanState();
    };
    verify(device);
    for(unsigned i=0;i<256;i++){
        for(int j=0;j<8;j++) if(i&(1<<j)){
            device.rs[16*j+i%16]^=0x80808080u;
            device.tss[j/2][16*(j%2)+i%16]^=0x80000001u;
        }
        verify(device); verify(device);
    }
    State alt;
    for(unsigned i=1;i<=5000;i++){
        device.rs[i%device.rs.size()]^=i;
        device.tss[i%4][i%32]+=i;
        device.vs_handle++;
        if(i%7==0){
            device.psc[i%16][2]=float(i);
            TouchState(device,&device.psc[i%16],16);
        }
        if(i%17==0){device.material[3]+=1; TouchAllState();}
        verify(device);
        if(i%31==0){alt.simple[i%2048]++; verify(alt); verify(device);}
    }
    puts("PASS 4096 bits, 256 subsets, unmarked writes, fallback, wire bytes");
}
template<bool fast> double bench(unsigned mode,size_t& sum){
    Probe p;
    device=State{};
    p.send<fast>(device);
    p.b.bytes.reserve(4096);
    sum=0;
    auto t=Clock::now();
    for(unsigned i=1;i<=200000;i++){
        if(mode) device.rs[92]=i;
        if(mode>=2) device.tss[0][i%22]=i;
        if(mode==3) for(unsigned j=0;j<128;j+=16) device.rs[j]=i;
        p.send<fast>(device);
        sum+=p.b.bytes.size();
    }
    return Ns(t)/2e5;
}
int main(){
    check();
    for(unsigned m=0;m<4;m++) for(int k=0;k<4;k++){
        size_t x,y;
        double a,b;
        if(k&1){b=bench<true>(m,y); a=bench<false>(m,x);}
        else {a=bench<false>(m,x); b=bench<true>(m,y);}
        assert(x==y && bool(x)==bool(m));
        printf("mode %u old %.1f new %.1f ns/plain capture, %zu bytes\n",m,a,b,x);
    }
}
"""
Path("build").mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(prefix="queue11-",dir="build") as tmp:
    root = Path(tmp).resolve()
    env = dict(os.environ,TEMP=str(root),TMP=str(root),TMPDIR=str(root))
    exe = root/"check.exe"
    subprocess.run(["g++","-std=c++20","-O2","-msse4.1","-Iwork/runtime",
                    "-x","c++","-","-o",str(exe)],input=cpp.encode("ascii"),check=True,env=env)
    subprocess.run([exe],check=True,env=env,cwd=root,timeout=30)
