"""Check state packet replay and both generation counters against the previous code."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import queue25 as patch

path = "gpu/render_thread.cpp"
q = (Path("work/runtime") / path).read_text("ascii")
new = patch.runtime(path, q, str.replace)
old = patch.runtime(path, new, str.replace, reverse=True)
assert old != new == q and patch.runtime(path, old, str.replace) == patch.runtime(path, new, str.replace) == new
assert patch.runtime("other", old, str.replace) == old
for a, b in patch.OPS:
    for src in (old.replace(a, b), new.replace(b, "")):
        try:
            patch.runtime(path, src, str.replace)
        except ValueError:
            continue
        raise AssertionError("Incomplete replay patch accepted")


def part(src, a, b):
    i = src.index(a)
    return src[i:src.index(b, i)]


head = r"""
#include "gpu/vertex.h"
#include "gpu/geometry08.h"
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <type_traits>
#include <vector>
using namespace gpu;
""" + part(q, "constexpr uint32_t kHeaderBytes", "// the plain data in State") + r"""
constexpr size_t rs=offsetof(State,rs), vs=offsetof(State,vsc), st=offsetof(State,streams);
constexpr size_t ps=offsetof(State,psc), tex=offsetof(State,textures);
struct Probe {
    State state_{};
    uint64_t g_vsc_generation=1,g_state_generation=1;
    // Deterministic ring stand-in. queue13 exercises the real ring.
    uint32_t Resolve(const uint8_t* p){
        uint32_t h;
        std::memcpy(&h,p,4);
        return h^0x80000000u;
    }
"""


def replay(tag, src):
    return "\n    [[gnu::noinline]] void " + tag + "(const Batch& b,const Cmd& c){\n" + part(
        src, "        const uint8_t* data = b.bytes.data() + c.data;", "            case Op::Lists:") + r"""
            default: assert(false);
        }
    }
"""


body = r"""
};
using U = uint32_t;
void add(Batch& b,U off,U n,U word,bool header=false){
    U head[]={header?off|kHeaderRecord:off,n};
    size_t pos=b.bytes.size();
    b.bytes.resize(pos+8+n);
    auto* out=b.bytes.data()+pos;
    std::memcpy(out,head,8);
    for(U j=0;j<n;j++) out[j+8]=uint8_t(word>>(8*(j%4)));
}
Cmd make(Batch& b,int mode,U seed){
    Cmd c{Op::State};
    c.data=U(b.bytes.size());
    auto put=[&](U o,U n){add(b,o,n,seed);};
    auto header=[&](U o){add(b,o,24,seed,true);};
    switch(mode){
    case 0:header(st);break;
    case 1:put(rs,64);break;
    case 2:put(vs,64);put(vs+64,64);put(vs+128,64);put(vs+192,64);break;
    case 3:put(rs,64);put(st+4,4);put(vs,64);put(rs+128,24);put(st+16,16);put(rs+64,64);break;
    case 4:put(rs,64);header(tex);header(st);break;
    case 5:put(st+4,4);header(st);break;
    case 6:put(rs,24);put(st,4);put(vs,8);put(rs+128,24);put(st+16,4);put(rs+64,8);break;
    case 7:put(rs,64);put(rs+64,64);put(rs+128,64);put(rs+192,64);break;
    case 8:header(st);header(tex);header(st+8);header(tex+4);break;
    }
    c.size=U(b.bytes.size())-c.data;
    return c;
}
template<class Fun> double bench(int mode,Fun fn,uint64_t& sum){
    Probe p;Batch b;
    for(int i=0;i<32;i++) b.cmds.push_back(make(b,mode,i+1));
    auto start=std::chrono::steady_clock::now();
    for(U i=0;i<7000;i++)for(auto& c:b.cmds)fn(p,b,c);
    auto dt=std::chrono::steady_clock::now()-start;
    sum=p.g_state_generation+p.g_vsc_generation+p.state_.streams[0].vb+p.state_.rs[0]+p.state_.textures[0];
    return std::chrono::duration<double,std::nano>(dt).count()/224000;
}
"""

# Replay only writes to ordinary data ranges. Check boundary classification
# independently too, including ends in the gap occupied by shader pointers.
def classify(name, layout, flags):
    return "    unsigned " + name + r"""(size_t lo,size_t hi){
        auto* s=reinterpret_cast<uint8_t*>(&state_);
        bool vsc_changed=false,other_changed=false;
""" + layout + "\n" + flags + r"""
        return unsigned(vsc_changed)+2u*unsigned(other_changed);
    }
"""


cpp = head + replay("before", old) + replay("after", new) + classify(
    "prior", patch.OFFSETS, patch.FLAGS) + classify("current", patch.LAYOUT, patch.SPLIT) + classify(
    "broken", patch.LAYOUT, patch.SPLIT.replace("hi <= streams_end", "hi < streams_end")) + body + r"""
void verify(){
    Probe a,b;
    unsigned mutations=0;
    const size_t edges[]={0,st,st+sizeof(State::streams),vs,ps,sizeof(State)};
    for(auto left:edges)for(auto right:edges)
        for(int x=-4;x<=4;x++)for(int y=-4;y<=4;y++){
            size_t lo=left+x, hi=right+y;
            if(lo>hi || hi>sizeof(State))continue;
            auto ref=a.prior(lo,hi);
            assert(ref==b.current(lo,hi));
            mutations+=ref!=b.broken(lo,hi);
        }
    assert(mutations && b.current(st,st+sizeof(State::streams))==0);
    assert(b.current(vs,ps)==1 && b.current(ps-1,ps+1)==3);
    Batch batch;
    batch.vs={std::make_shared<VertexShader>(),nullptr};
    batch.ps={std::make_shared<PixelShader>(),nullptr};
    // Include shader-only commands, unaligned packet starts and growth.
    batch.bytes.push_back(0x57);
    for(U i=1;i<=5000;i++){
        Cmd c{Op::State};c.data=U(batch.bytes.size());
        if(i%7==0)c.a=1+i%2;
        if(i%11==0)c.b=1+i%2;
        if(i%13==0)c.a=c.b=1+i%2;
        else{
            add(batch,rs+i%67,1+i%64,i);
            add(batch,rs+3,24,~i);
            add(batch,st-4+i%8,1+i%128,i+7);
            add(batch,ps-32+i%17,1+i%64,~i);
            add(batch,tex,24,i/2,true);
            add(batch,st,24,17,true);
        }
        c.size=U(batch.bytes.size())-c.data;
        batch.cmds.push_back(c);
    }
    auto same=[&](const Cmd& c){
        a.before(batch,c);b.after(batch,c);
        assert(a.g_vsc_generation==b.g_vsc_generation);
        assert(a.g_state_generation==b.g_state_generation);
        assert(a.state_.vs==b.state_.vs && a.state_.ps==b.state_.ps);
        auto* x=(const uint8_t*)&a.state_;auto* y=(const uint8_t*)&b.state_;
        assert(!memcmp(x+rs,y+rs,offsetof(State,vs)-rs));
        assert(!memcmp(x+vs,y+vs,ps+sizeof(State::psc)-vs));
    };
    const auto bytes=batch.bytes;
    for(auto& c:batch.cmds)same(c);
    assert(batch.bytes==bytes);
    for(int mode=0;mode<9;mode++){
        Cmd c=make(batch,mode,1234);
        same(c);
        auto v=b.g_vsc_generation,g=b.g_state_generation;
        same(c);
        if(mode==0 || mode==5 || mode==8)
            assert(v==b.g_vsc_generation && g==b.g_state_generation);
        if(mode==2)assert(g==b.g_state_generation && v+1==b.g_vsc_generation);
        if(mode==3)assert(g+1==b.g_state_generation && v+1==b.g_vsc_generation);
    }
    printf("PASS 5000 commands, ordered overlap, shader nulls, repeated headers, %u rejected boundary cases\n",mutations);
}
int main(){
    verify();
    for(int m=0;m<9;m++){
        double t[2][11];uint64_t sums[2];
        for(int j=0;j<11;j++){
            for(int side:{j&1,1-(j&1)}){
                if(!side)t[0][j]=bench(m,[](Probe& p,auto& b,auto& c){p.before(b,c);},sums[0]);
                else t[1][j]=bench(m,[](Probe& p,auto& b,auto& c){p.after(b,c);},sums[1]);
            }
            assert(sums[0] && sums[0]==sums[1]);
        }
        for(auto& row:t)std::sort(row,row+11);
        printf("mode %d prior %.2f current %.2f ns/command\n",m,t[0][5],t[1][5]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-queue25-") as tmp:
    exe = Path(tmp, "replay.exe")
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    subprocess.run(["g++", "-std=c++20", "-O2", "-fno-strict-aliasing", "-pipe", "-Iwork/runtime",
                    "-x", "c++", "-", "-o", exe], input=cpp.encode("ascii"), env=env, check=True)
    out = subprocess.check_output([exe], text=True, env=env, timeout=40)
    assert out.startswith("PASS 5000 ") and out.count("ns/command") == 9
    print(out, end="")
