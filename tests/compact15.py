"""Exercise batch growth and the real command encoder/decoder without deko3d."""
from pathlib import Path
import os, subprocess, sys, tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import compact15

q = Path("work/runtime/gpu/render_thread.cpp").read_text("ascii")
old = q
for a, b in reversed(compact15.CHANGES):
    assert old.count(b) == 1
    old = old.replace(b, a)
assert compact15.runtime("gpu/render_thread.cpp", old, str.replace) == q


def part(start, end):
    i = q.index(start)
    return q[i:q.index(end, i)]


src = r"""
#include "gpu/vertex.h"
#include "gpu/geometry08.h"
#include <cassert>
#include <cstdio>
#include <cstring>
#include <type_traits>
#include <vector>
using namespace gpu;
""" + part("constexpr uint32_t kHeaderBytes", "// the plain data in State") + r"""
namespace kernel {
    uint8_t guest[256]{};
    const uint8_t* HostPtr(unsigned addr) { assert(addr<256);return guest+addr; }
}
struct Probe {
    Batch b, *cur_=&b;
    State state_,sent_;
    uint32_t g_vsc_generation=0, g_state_generation=0;
    Probe* inner_=this;
    Surface lhs{},rhs{};
    uint32_t n=0,r=0,p=0;
    void Present(Surface s){ lhs=s; }
    void Copy(Surface a,Surface d,unsigned k,unsigned x,unsigned y){
        lhs=a;rhs=d;n=k;r=x;p=y;
    }
    static unsigned Scratch(const void* bytes,unsigned size){
        assert(size>=4);unsigned i;memcpy(&i,bytes,4);return i;
    }
    static void Snapshot(unsigned h,uint8_t* dst){
        memset(dst,0,24);memcpy(dst,&h,4);
    }
    static unsigned Resolve(const uint8_t* ptr){
        unsigned h;memcpy(&h,ptr,4);return h+0x1000;
    }
""" + part("    uint32_t Put(", "    void ReadBack(") + part(
    "    uint32_t PutHeader(", "    // a snapshot for a State") + r"""
    void submit(const Surface& src,const Surface& dst,uint32_t count,uint32_t src_rects,uint32_t dst_points){
""" + part("        Cmd c{Op::Copy};","        Use(src.header);") + r"""
    }
    void frame(const Surface& front){
""" + part("        Cmd c{Op::Present};","        Use(front.header);") + r"""
    }
    void shaders(const State& s){
        Cmd c{Op::State};
        size_t first=b.bytes.size();
""" + part("        if (s.vs.get() != sent_.vs.get())", "    // resources by guest header") + r"""
    void play(const Batch& b,const Cmd& c){
""" + part("        const uint8_t* data = b.bytes.data() + c.data;", "            case Op::Lists:") + r"""
#define __SWITCH__
""" + part("            case Op::Copy: {", "            case Op::Sync:") + r"""
#undef __SWITCH__
        default: assert(false);
        }
    }
};

int main(){
    Cmd clear{Op::Clear};
    clear.f=0.875f;
    Cmd draw{Op::Draw};
    assert(draw.limits.hi==0 && draw.limits.lo==1 && clear.f==0.875f);
    Probe q;
    State s;
    auto a=std::make_shared<VertexShader>(), b=std::make_shared<VertexShader>();
    auto z=std::make_shared<PixelShader>();
    const auto surface=[](unsigned i){
        Surface x; x.header=i; x.size=i*123u; x.format=~i; x.data=i^0x11223344u; return x;
    };
    const auto same=[](Surface actual,Surface want){
        want.header+=0x1000u;
        assert(!memcmp(&actual,&want,sizeof(actual)));
    };
    for(unsigned i=0;i<4096;i++){
        const unsigned x=i+23,y=i+432;
        memcpy(kernel::guest+16,&x,4);memcpy(kernel::guest+64,&y,4);
        q.submit(surface(i),surface(i+11),i%3,i%2?16:0,i%5?64:0);
        q.frame(surface(i+991));
        s.vs=i%3==2?nullptr:i%3?b:a;
        s.ps=i%4<2?z:nullptr;
        q.shaders(s);q.shaders(s);
    }
    assert(q.b.cmds.size()==4096*3 && q.b.cmds[0].size==0);
    memset(kernel::guest,0xff,256);
    for(unsigned i=0;i<4096;i++){
        q.play(q.b,q.b.cmds[3*i]);
        same(q.lhs,surface(i));same(q.rhs,surface(i+11));
        assert(q.n==i%3 && q.r==(i%3 && i%2?i+23:0) && q.p==(i%3 && i%5?i+432:0));
        q.play(q.b,q.b.cmds[3*i+1]);same(q.lhs,surface(i+991));
        q.play(q.b,q.b.cmds[3*i+2]);
        assert(q.state_.vs==(i%3==2?nullptr:i%3?b:a));
        assert(q.state_.ps==(i%4<2?z:nullptr));
        assert(q.g_state_generation==i+1 && !q.g_vsc_generation);
    }
    printf("PASS %zu byte commands, %zu replays, offsets, surface copies, shader updates and nulls\n",
           sizeof(Cmd),q.b.cmds.size());
}
"""
with tempfile.TemporaryDirectory(prefix="compact15-") as tmp:
    exe = Path(tmp) / "probe.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-Iwork/generated",
                    "-x", "c++", "-", "-o", exe], check=True, input=src.encode("ascii"))
    subprocess.run([exe], check=True, timeout=30)
