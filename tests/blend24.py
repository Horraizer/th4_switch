"""Probe installed material idle guards, dispatch, batch waits and Deko fallback."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import blend24

for unit, (name, _) in blend24.PINS.items():
    text = Path(f"work/generated/x86_recomp.{unit}.cpp").read_text("ascii")
    blend24.check(unit, text)
    marker = "X86_FUNC(__imp__sub_" + name + ")"
    try:
        blend24.check(unit, text.replace(marker, marker + " "))
    except ValueError:
        pass
    else:
        raise AssertionError("unrecognized change at " + name)


def cut(s, a, b):
    i = s.index(a)
    return s[i:s.index(b, i)]


r = Path("work/runtime/gpu/render_thread.cpp").read_text("ascii")
h = Path("work/runtime/gpu/backend.h").read_text("ascii")
x = Path("work/runtime/xdk/d3d8.cpp").read_text("ascii")
d = Path("work/switch/deko.cpp").read_text("ascii")
assert blend24.CHECK in x and blend24.THREAD in r and blend24.DEKO in d
assert "virtual void SubmitBlend24(uint32_t) { Flush(); }" in h
assert "virtual void FlushBlend24(uint32_t) { Flush(); }" in h
for func in ("void SyncLate(", "void ReadBack("):
    assert "exposed24_ |= 4;" in cut(r, func, "\n    }")
assert "Cmd c{Op::Sync}; exposed24_ |= 4;" in r
assert r.index("Execute(*b, c)") < r.index("done_.store(id)")
cpp = r"""
#include <cstdint>
#include <vector>
#include <map>
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <mutex>
#include "kernel/memory.h"
using U=uint32_t;
std::map<U,U> word;
U R32(U p){return word.at(p);}
constexpr U S=0x80100000, B=0xb0000100, Z=0xb0000200, P=0xd0010000, A=0x81000000;
U capacity=640*480*4;
namespace mem {
bool IsCommitted(U v){return v!=0;}
U VirtualFromPhysical(U v){return v<kPhysicalSize ? v|kContiguousBase : v;}
U AllocationSize(U v){return v==A ? capacity : 640*480*4;}
}
struct X86Context { U esp=P; };
namespace gpu { struct Surface { U header{},data{},format{},size{}; }; }
struct { gpu::Surface rt,zs; } g_state;
U g_buffers[]={0,B},g_depth=Z,kDevRenderTarget=S,kDevDepth=Z;
U Dev(U key){return key;}
#define LOG_FIRST(...) ((void)0)
#define LOGI(...) std::printf(__VA_ARGS__)
#define LOGR LOGI
#define DK_GATE() if(stopped)return
struct Target {
    int img=0; bool drawn=true, depth=false;
    U data=A,gfmt=0x11e29,gw=640,gh=480,bytes=640*480*4;
};
struct Deko {
    struct { bool open=true; bool WorkOpen(){return open;} } core_;
    bool rendering_=true, stopped=false;
    Target target{},*draw_rt_=&target;
    int* rend_color_=&target.img;
    std::mutex late_lock_;
    struct Late { uint64_t work[3]{}; };
    std::map<U,Late> late_;
    uint64_t completed_=4;
    int full=0,async=0,hazard=0;
    void Hazard(bool all){assert(all); ++hazard;}
    void Submit(bool wait){if(wait)++full;else {++async;assert(async==hazard);}}
""" + cut(d, "    void Flush() override", "    void SetGamma(").replace(" override","") + r"""
};
""" + cut(r, "enum class WaitFor", "struct Cmd {") + r"""
struct Cmd {Op op; U a=0;};
struct Batch { uint64_t id=1; std::vector<Cmd> cmds; };
struct Thread {
    Batch b{},*cur_=&b;
    Deko dk{},*inner_=&dk;
    uint64_t done=0,submitted=0,last_present_=0;
    unsigned markers=0;
    uint64_t Submit(){
        assert(done==submitted);
        for(auto c:b.cmds){
            if(c.op==Op::Flush && c.a){assert(c.a==A);++markers;}
            switch(c.op){
""" + cut(r, "case Op::Flush:", "case Op::Gamma:") + r"""
                default: break;
            }
        }
        b.cmds.clear();
        return submitted=b.id++;
    }
    void Wait(uint64_t id,WaitFor k,const char*){
        assert(id==submitted && id>done && k==WaitFor::Flush);
        done=id;
    }
    void FlushProjectionScratch(){assert(false);}
""" + cut(r,"    void FlushBlend24(","    unsigned scratch_saved_").replace(" override","") + \
    cut(r,"    uint64_t idle_batch_", "    void SetGamma(").replace(" override","") + \
    cut(r,"    void ClearReport() override","    bool FencePending(").replace(" override","") + r"""
} backend, *g_backend=&backend;
std::mutex g_lock;
bool ProjectionScratch16(const X86Context&){return false;}
#define HLE_STDCALL(name,n) int name(X86Context& ctx)
""" + cut(x,"gpu::Surface SurfaceOf(", "uint32_t NewSurface(") + \
    cut(x,"// The SDK tail-jumps. 3BA30", "// 0x444E6") + \
    cut(x,"HLE_STDCALL(D3D_KickOffAndWaitForIdle,", "HLE_FASTCALL(CDevice_KickOff") + r"""
int main(){
    X86Context ctx;
    word={{P,0x3ba52},{P+0x74,0x297a2},{0x25bd84,1},{0x25bd88,2},
          {0x25baa4,S},{0x25ba9c,B},{0x25baa0,Z}};
    for(U h:{S,B,Z}){
        word[h]=0xd0001;
        word[h+4]=h==S?0x1000000:h==B?0x1200000:0x1400000;
        word[h+12]=h==S?0x11e29:h==B?0x11e21:0x12e21;
        word[h+16]=0x271df27f;
    }
    g_state={SurfaceOf(S),SurfaceOf(Z)};
    Thread& t=backend;
    auto& dk=t.dk;
    auto run=[&](bool marker,bool fast){
        auto n=t.markers; auto m=t.done;
        auto f=dk.full, a=dk.async;
        assert(!D3D_KickOffAndWaitForIdle(ctx));
        assert(t.markers==n+marker && dk.full==f+!fast && dk.async==a+fast);
        assert(t.done==m+1 && t.done==t.submitted && dk.completed_==4);
        t.b.cmds.push_back({Op::Draw});
    };
    t.b.cmds.push_back({Op::Draw});
    if(std::getenv("THPS_REFERENCE_REVERT")){
        run(false,false);
        puts("PASS reference");
        return 0;
    }
    run(true,true);
    t.b.cmds.clear();
    t.Flush(); assert(dk.full==1);
    t.Flush(); assert(dk.full==1);
    t.b.cmds.push_back({Op::Draw});
    auto bad=[&](U& field,U v){U saved=field;field=v;run(false,false);field=saved;};
    bad(ctx.esp,1);bad(word[P],0x56ce5);bad(word[P],0x3763a);bad(word[P+0x74],0);
    bad(word[0x25bd84],0);bad(word[0x25bd88],1);bad(word[0x25baa4],B);
    bad(word[S],0);bad(g_state.rt.data,0);bad(word[S+12],0);bad(word[B+16],0);
    bad(word[B+4],word[S+4]);bad(word[B+4],word[S+4]+4096);
    bad(word[B+4],A);bad(word[B+4],0xf1000000);bad(word[B+4],0x3ffff00);
    bad(capacity,640*480*4-1);bad(g_depth,0);bad(g_state.zs.format,0);
    t.Fence();run(false,false);run(true,true);
    t.ClearReport();run(false,false);
    t.GetReport(4);run(false,false);
    t.exposed24_=4;run(false,false);
    dk.late_[1].work[2]=5;run(true,false);
    dk.late_[1].work[2]=4;run(true,true);
    dk.core_.open=false;run(true,false);dk.core_.open=true;
    dk.rendering_=false;run(true,false);dk.rendering_=true;
    dk.target.data++;run(true,false);dk.target.data--;
    dk.target.drawn=false;run(true,false);dk.target.drawn=true;
    dk.draw_rt_=nullptr;run(true,false);dk.draw_rt_=&dk.target;
    run(true,true);
    assert(dk.async==dk.hazard);
    puts("PASS blend24 context, backing, exposure, order, late copies, idle successor");
}
"""
with tempfile.TemporaryDirectory(prefix="th4-blend24-") as tmp:
    exe = Path(tmp) / "probe.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-x", "c++", "-", "-o", exe],
                   input=cpp.encode("ascii"), check=True)
    env = dict(os.environ)
    env.pop("THPS_REFERENCE_REVERT", None)
    env.pop("THPS_VERIFY_REVERT", None)
    subprocess.run([exe], check=True, timeout=12, env=env)
    env.update(THPS_REFERENCE_REVERT="1", THPS_VERIFY_REVERT="1")
    subprocess.run([exe], check=True, timeout=12, env=env)
