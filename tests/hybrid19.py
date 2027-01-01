"""Delayed real queue replay with overwritten sources and recycled batches."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import hybrid19 as patch

root = Path("work/runtime")
parts = {}
for p, pairs in patch.PATCH.items():
    q = patch.runtime(p, (root / p).read_text("ascii"), str.replace)
    before = q
    for a, b in pairs:
        assert q.count(b) == 1
        before = before.replace(b, a)
    assert patch.runtime(p, before, str.replace) == patch.runtime(p, q, str.replace) == q
    for a, _ in pairs:
        try:
            patch.runtime(p, before.replace(a, ""), str.replace)
        except ValueError:
            pass
        else:
            raise AssertionError(p)
    parts[p] = q
assert patch.runtime("other", "", str.replace) == ""

d = parts["xdk/d3d8.cpp"]
up = d[d.index("constexpr uint32_t kUpRing"):d.index("// bytes per vertex of the bound format")]
prior = up[up.index("void DrawUp("):].replace(patch.CALL, "").replace("void DrawUp(", "void Prior(")
cpp = r"""
#include <cassert>
""" + parts["gpu/render_thread.cpp"] + "\n" + (root / "gpu/vertex.cpp").read_text("ascii") + r"""
namespace gpu { uint64_t DirtyEpochNow(){return 0;} }
namespace logx {
void Write(Level, const char* fmt, ...) {
    if(std::strstr(fmt,"batches: lists")){
        va_list args;va_start(args,fmt);vfprintf(stderr,fmt,args);va_end(args);
        fputc('\n',stderr);
    }
}
}
static uint8_t ram[8<<20];
namespace kernel { uint8_t* g_base = ram; }
namespace mem {
uint32_t VirtualFromPhysical(uint32_t a){return a;}
uint32_t PhysicalFromVirtual(uint32_t a){return a;}
bool IsCommitted(uint32_t a){return a<sizeof(ram);}
uint32_t AllocSystem(uint32_t n,uint32_t){return n==20?0x10000:0x20000;}
uint32_t AllocContiguous(uint32_t,uint32_t,uint32_t,uint32_t){return 2<<20;}
}
using namespace kernel;
using namespace gpu;
static State g_state;
namespace d3d { gpu::State& State(){return g_state;} }
static std::unique_ptr<Backend> g_backend;
static void SyncDeferred(){}
""" + up + prior + r"""
static std::atomic<bool> hold, entered;
static uint32_t seen, owned;
static uint64_t replayBytes;
struct Sink final:Backend{
    bool Init(uint32_t,uint32_t) override{return true;}
    void Clear(const State&,uint32_t,const uint8_t*,uint32_t,uint32_t,float,uint32_t) override{}
    void Copy(const Surface&,const Surface&,uint32_t,uint32_t,uint32_t) override{}
    void Present(const Surface&) override{}
    void Sync(uint32_t,uint32_t) override{}
    void SyncLate(uint32_t) override{}
    void Flush() override{}
    void SetGamma(const uint8_t*) override{}
    void Draw(const State& s,uint32_t p,uint32_t first,uint32_t n,const uint8_t* ip) override{
        entered=true;
        while(hold) std::this_thread::yield();
        Assembled a;
        assert(first==0 && !ip && Assemble(s,p,0,n,nullptr,a));
        assert(a.buffer_count==1 && a.draw_count==n && a.vertex_count==n);
        assert(a.strip==(p==4 || p==6));
        assert(a.native_prim==((p==7 || p==8)?p:0));
        auto& v=a.buffers[0];
        assert(v.stride==s.streams[0].stride && v.bytes==v.stride*n);
        ++seen;
        assert(s.simple[0]==std::min(1808u,seen) && s.simple[1]==p && s.simple[2]==n);
        for(unsigned k=0;k<v.bytes;k++) assert(v.src[k]==uint8_t(seen*37+k));
        if(!s.streams[0].vb && p!=5 && p!=8) ++owned;
        replayBytes+=v.bytes;
    }
};
static unsigned issued, wraps;
static uint64_t ringBytes;
static void send(bool old,unsigned p,unsigned n,unsigned stride,unsigned vs,bool ring){
    static uint8_t src[4200*32];
    g_state.vs_handle=vs;
    g_state.streams[0]={77,36};
    TouchState(g_state,&g_state.simple[0],12);
    g_state.simple[0]=std::min(1808u,++issued);g_state.simple[1]=p;g_state.simple[2]=n;
    for(unsigned k=0;k<n*stride;k++)src[k]=uint8_t(issued*37+k);
    auto pos=g_up_pos;
    (old?Prior:DrawUp)(p,n,src,stride);
    std::memset(src,0xee,n*stride);
    assert(g_state.streams[0].vb==77 && g_state.streams[0].stride==36);
    assert((g_up_pos!=pos)==ring);
    if(ring) ringBytes+=n*stride;
    if(g_up_pos<pos)++wraps;
}
int main(){
    assert(g_draw_copy && !g_track_state);
    g_native_polygons=true;
    g_backend=CreateThreadedBackend(std::make_unique<Sink>());
    uint8_t bad[128]{};
    g_state.vs_handle=0x142;
    g_state.streams[0]={0,24};
    assert(!g_backend->DrawOwnedUp(g_state,6,2,bad));
    assert(!g_backend->DrawOwnedUp(g_state,8,4,bad));
    assert(!g_backend->DrawOwnedUp(g_state,6,4097,bad));
    g_state.vs_handle=0x8001;
    assert(!g_backend->DrawOwnedUp(g_state,6,4,bad));
    g_state.vs_handle=0x142;
    g_native_polygons=false;
    assert(!g_backend->DrawOwnedUp(g_state,6,4,bad));
    g_native_polygons=true;
    for(bool old:{true,false}){
        unsigned prev=owned;
        uint64_t bytes=replayBytes, staged=ringBytes;
        hold=!old; entered=false;
        for(unsigned i=0;i<900;i++){
            unsigned j=(i/3)%3;
            send(old,j==0?4:j==1?6:7,i%41==0?4096:512+i%13,
                 i%3==0?16:i%3==1?24:28,i%3==0?0x42:i%3==1?0x142:0x144,old);
        }
        if(!old){
            while(!entered) std::this_thread::yield();
            std::memset(ram+g_up_ring,0x77,kUpRing);
            hold=false;
        }
        g_backend->Flush();
        assert(seen==issued && owned-prev==(old?0:900));
        assert((ringBytes-staged)==(old?replayBytes-bytes:0));
        assert(replayBytes-bytes>2*kUpRing && wraps>=2);
        printf("%s replay %llu staged %llu\n",old?"prior":"owned",
               (unsigned long long)(replayBytes-bytes),(unsigned long long)(ringBytes-staged));
    }
    send(false,6,4,28,0x144,false);
    send(false,5,3,24,0x142,false);
    send(false,8,4,28,0x144,false);
    send(false,6,4097,24,0x142,true);
    send(false,6,4,28,0x142,true);
    send(false,5,4,24,0x142,true);
    TouchSimple(g_state,kMCountEnable>>2);
    g_state.simple[kMCountEnable>>2]=1;
    send(false,6,4,28,0x144,true);
    TouchSimple(g_state,kMCountEnable>>2);
    g_state.simple[kMCountEnable>>2]=0;
    send(false,6,4,28,0x144,false);
    send(false,6,4,28,0x144,false);
    for(unsigned i=0;i<600;i++)g_backend->Present({});
    g_backend->Flush();
    assert(seen==issued && owned==903 && g_draw_copy);
    g_backend.reset();
    printf("PASS %u draws %u ring wraps %u owned\n",seen,wraps,owned);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-hybrid19-") as tmp:
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp,
               THPS_VERIFY_QUADS="1", THPS_VERIFY_STATE="1")
    for key in ("FNR3_TRACK_STATE", "FNR3_SYNC_DRAWS", "FNR3_DRAW_COPY", "FNR3_WIDE_VIEW"):
        env.pop(key, None)
    h = Path(tmp, "gpu/backend.h")
    h.parent.mkdir()
    h.write_bytes(parts["gpu/backend.h"].encode("ascii"))
    exe = Path(tmp, "test.exe")
    subprocess.run(["g++", "-std=c++20", "-O2", "-msse4.1", "-I"+tmp, "-Iwork/runtime",
                    "-Iwork/generated", "-pipe", "-x", "c++", "-", "-o", str(exe)],
                   input=cpp.encode("ascii"), env=env, check=True)
    out = subprocess.run([exe], env=env, timeout=30, check=True, capture_output=True, text=True)
    print(out.stdout + out.stderr, end="")
    assert "UP batches: lists 2, merged 0, ring bytes avoided 184" in out.stderr
    assert "verified batches: lists 2, calls 2, bytes 184" in out.stderr
    assert "verified owned UP: draws 903, ring bytes avoided 12327824" in out.stderr
