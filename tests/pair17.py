"""Compare the emitted 4928 calls and list fallback against instrumented D3D."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import draw13
import pair17 as patch

src = Path("work/runtime/xdk/d3d8.cpp").read_text("ascii")
unit = Path("work/generated/x86_recomp.14.cpp").read_text("ascii")
raw = unit.replace(patch.DECL, "").replace(patch.OPEN, "").replace(patch.CLOSE, "")
assert raw != unit and patch.overlay(unit) == patch.overlay(raw) == unit
start = raw.index("#ifdef THPS_REFERENCE_STACK", raw.index(patch.ENTRY))
original = raw[start:raw.index("\t// 000378D5", start)]
for bad in (raw.replace(original, original.replace("ctx.esi", "ctx.edi")),
            unit.replace(patch.CLOSE, ""), unit.replace(patch.DECL, "")):
    try:
        patch.overlay(bad)
    except ValueError:
        pass
    else:
        raise AssertionError("Changed guest site accepted")


def function(head):
    return src[src.index(head):].split("\n}", 1)[0] + "\n}\n"


bind = function("HLE_STDCALL(D3DDevice_SetStreamSource,")
draw = function("HLE_STDCALL(D3DDevice_DrawIndexedVertices,")
# pair17 hashes the pre-lock19 bodies. Undo only the guard spelling
# for those hashes, then compile the actual deduced guard below.
guard = "std::lock_guard lock(g_lock);"
legacy = "std::lock_guard<std::recursive_mutex> lock(g_lock);"
assert bind.count(guard) == draw.count(guard) == 1
fused = patch.FUSED.replace(legacy, guard)
fused = fused.replace("@bind@", patch.body(bind.replace(guard, legacy), "SetStreamSource", patch.BIND))
fused = fused.replace("@draw@", patch.body(draw.replace(guard, legacy), "DrawIndexedVertices", patch.DRAW))
up = function("void DrawUp(")
call = function("HLE_STDCALL(D3DDevice_DrawVerticesUP,")
host = Path("work/test/d3d8.cpp").read_text("ascii")
for piece in (bind, draw, fused, up, call):
    assert src.count(piece) == host.count(piece) == 1
for name, pin, piece in (("SetStreamSource", patch.BIND, bind), ("DrawIndexedVertices", patch.DRAW, draw)):
    try:
        patch.body(piece.replace(guard, legacy).replace("return 0;", "return 1;"), name, pin)
    except ValueError:
        pass
    else:
        raise AssertionError("Changed HLE entry accepted")

cpp = r"""
#include "xdk/hle.h"
#include "stack10.h"
#include "gpu/movie18.h"
namespace app { bool Widescreen() {return true;} }
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <windows.h>
using namespace kernel;
namespace kernel { uint8_t* g_base; }
struct Lock : std::recursive_mutex {
    unsigned locks = 0, depth = 0;
    void lock(){std::recursive_mutex::lock(); ++locks; ++depth;}
    void unlock(){--depth; std::recursive_mutex::unlock();}
} g_lock;
struct Stream { unsigned vb, stride; };
struct State { Stream streams[16]; unsigned vs_handle; } g_state;
constexpr unsigned kStreams=0x20100, kStreamSize=XDK_Stream_Size, kDevPush=0;
struct Trace {
    unsigned a, b, refs, drop, walks, sync, draws, lists, copies, vb, stride;
    unsigned prim, count, index, bytes;
    Stream stream;
    unsigned stack[4];
} log17;
static unsigned g_walk, flags, sp, cursor;
static void AddRef(X86Context& c,unsigned v){
    assert(g_lock.depth); ++log17.refs; log17.a=v;
    if(flags&4) W16(c.ebp+10,0x7a11);
}
static void Release(X86Context& c,unsigned v){
    assert(g_lock.depth); ++log17.drop; log17.b=v;
    if(flags&8) W32(c.ebp+48,0x20150);
}
static unsigned Dev(int){return cursor;}
static void Walk(unsigned end){
    assert(g_lock.depth); g_walk=end; ++log17.walks;
    if(flags&16) W32(sp-8,117);
}
static void SyncDeferred(){
    assert(g_lock.depth); ++log17.sync;
    if(flags&32) W32(sp-12,7);
}
struct Backend {
    void Draw(const State& s,unsigned p,unsigned start,unsigned n,const uint8_t* idx){
        assert(!start && g_lock.depth);
        ++log17.draws; log17.stream=s.streams[0];
        log17.prim=p; log17.count=n; log17.index=idx ? unsigned(idx-g_base):0;
    }
    bool DrawLists(const State& s,unsigned p,unsigned n,const void* data){
        assert(!s.streams[0].vb && g_lock.depth && data==HostPtr(0x20200));
        ++log17.lists; log17.prim=p; log17.count=n;
        log17.bytes=n*s.streams[0].stride;
        return flags&1;
    }
} backend, *g_backend;
unsigned UpVertices(const void* src,unsigned n){
    assert(src==HostPtr(0x20200)); ++log17.copies; log17.bytes=n; return 88;
}
""" + draw13.WORDS + (bind+draw+fused+up+call).replace(
    "lock_guard<std::recursive_mutex>", "lock_guard<Lock>") + """
static void prior(X86Context& ctx,uint8_t* base){
""" + original + r"""
}
static Trace run(bool fast,X86Context& c){
    log17={}; g_lock.locks=0; g_state={}; g_walk=32; cursor=(flags&2)?36:32;
    g_backend=(flags&1)?&backend:nullptr;
    W32(kStreams+XDK_Stream_Buffer,(flags&64)?c.esi:321); W32(kStreams+XDK_Stream_Stride,12);
    W32(c.ebp+0x2c,5); W16(c.ebp+10,9); W32(c.ebp+48,(flags&128)?0:0xf0000123);
    (fast ? THPSStreamDraw17 : prior)(c,g_base);
    assert(!g_lock.depth && g_lock.locks==(fast?1:2));
    assert(log17.refs==1 && log17.drop==1 && log17.sync==1);
    assert(log17.walks==!!(flags&2) && log17.draws==(flags&1) && g_walk==cursor);
    assert(c.esp==sp && !c.eax);
    assert(g_state.streams[0].vb==c.esi && g_state.streams[0].stride==24);
    log17.vb=R32(kStreams+XDK_Stream_Buffer); log17.stride=R32(kStreams+XDK_Stream_Stride);
    for(unsigned k=0;k<4;k++)log17.stack[k]=R32(sp-16+4*k);
    return log17;
}
int main(){
    g_base=(uint8_t*)VirtualAlloc(nullptr,1ull<<32,MEM_RESERVE,PAGE_NOACCESS);
    assert(g_base && VirtualAlloc(g_base+0x20000,8192,MEM_COMMIT,PAGE_READWRITE));
    unsigned checks=0, lists=0;
    for(unsigned edge:{0xd0100000u,0x04000000u,0x08000000u,0x0c000000u,0xf0000000u,0xf4000000u,0u}){
        for(auto p:{thps_va(edge-4096u),thps_va(edge)})
            assert(VirtualAlloc(g_base+p,p==0xfffff000u?4096:8192,MEM_COMMIT,PAGE_READWRITE));
        for(flags=0;flags<256;flags++){
            sp=edge-16+(flags%32);
            if(!edge)sp &= ~3u;
            X86Context a{}; a.ebp=0x20301; a.esp=sp; a.esi=456; a.edx=24; a.eax=1;
            X86Context b=a;
            auto p=run(false,a), q=run(true,b);
            assert(!std::memcmp(&a,&b,sizeof(a)) && !std::memcmp(&p,&q,sizeof(p)));
            ++checks;
        }
    }
    sp=0x20400; g_backend=&backend;
    for(flags=0;flags<4;flags++)for(unsigned p:{4u,5u,6u,8u})
    for(unsigned n:{0u,1u,3u,4u,12u,4095u,4096u,4104u})
    for(unsigned vs:{0x42u,0x142u,0x144u,0x8001u})for(unsigned stride:{0u,16u,24u,28u}){
        log17={}; g_state.streams[0]={77,36}; g_state.vs_handle=vs;
        g_walk=16; cursor=(flags&2)?24:16;
        X86Context c{}; c.esp=sp;
        W32(sp+4,p); W32(sp+8,n); W32(sp+12,0x20200); W32(sp+16,stride);
        GUEST(D3DDevice_DrawVerticesUP)(c,g_base);
        bool active=n && stride;
        bool format=(vs==0x42 && stride==16)||(vs==0x142 && stride==24)||(vs==0x144 && stride==28);
        bool eligible=active && n<=4096 && format && ((p==5 && n%3==0)||(p==8 && n%4==0));
        bool copy=active && !(eligible && (flags&1));
        assert(log17.walks==!!(flags&2) && log17.sync==active);
        assert(log17.lists==eligible && log17.bytes==n*stride);
        assert(log17.draws==copy && log17.copies==copy);
        if(copy)assert(log17.stream.vb==88 && log17.stream.stride==stride);
        assert(g_state.streams[0].vb==77 && g_state.streams[0].stride==36);
        ++lists;
    }
    printf("PASS %u stream pairs (2 locks to 1), %u inline and fallback cases\n",checks,lists);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-pair17-") as tmp:
    exe = Path(tmp) / "probe.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-Iwork/generated",
                    "-x", "c++", "-", "-o", exe], input=cpp.encode("ascii"), check=True)
    subprocess.run([exe], check=True, timeout=30)
