"""Differential stream bind, with 4928 CPU bodies on exceptional paths."""
from pathlib import Path
import os
import runpy
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import bind26 as patch
import draw13

for name in ("work/test/d3d8.cpp", "work/runtime/xdk/d3d8.cpp"):
    s = Path(name).read_text("ascii")
    raw = patch.runtime(patch.PATH, s, str.replace, reverse=True)
    assert raw != s and patch.runtime(patch.PATH, raw, str.replace) == s
    assert patch.runtime(patch.PATH, s, str.replace) == s
    assert patch.runtime("other", raw, str.replace) == raw
    for bad in (raw.replace("AddRef(ctx, vb);", "AddRef(ctx, old);"),
                raw.replace("0x78ffffu", "0x78fffeu"),
                s.replace("ram + old", "ram + vb"), s.replace(patch.END, "")):
        try:
            patch.runtime(patch.PATH, bad, str.replace)
        except ValueError:
            pass
        else:
            raise AssertionError("Changed references accepted")

refs = runpy.run_path("tests/device_ref06.py")["src"].split("using Ram =")[0]
before, after = s.split(patch.OPEN)[1].split(patch.END)[0].split("#else\n")
assert before in raw and patch.FAST in after
cpp = refs + r"""
#include "stack10.h"
#include <algorithm>
#include <windows.h>
constexpr unsigned kStreams=SYM(D3D_Streams), kStreamSize=XDK_Stream_Size, kDevPush=0;
struct Stream { unsigned vb, stride; };
struct State { Stream streams[16]; } g_state;
struct Trace { unsigned walk, sync, prim, count, addr, drawn; } tr;
static unsigned flags, sp, g_walk;
static std::recursive_mutex g_lock;
static unsigned Dev(unsigned){return flags&1;}
static void Walk(unsigned end){++tr.walk; g_walk=end; if(flags&2) W32(sp-8,93);}
static void SyncDeferred(){++tr.sync; if(flags&4) W32(sp-12,9);}
struct Backend {
    void Draw(const State&,unsigned p,unsigned zero,unsigned n,const uint8_t* idx){
        assert(!zero); ++tr.drawn; tr.prim=p; tr.count=n; tr.addr=idx?unsigned(idx-g_base):0;
    }
} backend, *g_backend;
""" + draw13.WORDS + before.replace("THPSStreamDraw17", "Prior26") + after + r"""
constexpr unsigned slot=kStreams+XDK_Stream_Buffer, stack=0xd0100000, mesh=0x20200;
constexpr unsigned a=0x20801,b=0x20903;
constexpr unsigned pages[]={0,0x20000,kStreams&~4095u,stack,0xd3fff000,0xd4000000,
                             0x80020000,0x07fff000,0x08000000,0x80000000,0x83fff000,0x0c000000};
struct Result {
    X86Context cpu;
    State state;
    Trace trace;
    unsigned icalls,freed;
};
static Result run(X86Func* fn,unsigned pos,unsigned bp,unsigned vb,unsigned old,unsigned val){
    for(auto p:pages) std::memset(g_base+p,0,4096);
    tr={}; g_walk=drops=calls=0; g_state={}; sp=pos;
    g_backend=(flags&8)?nullptr:&backend;
    Result r{};
    auto& c=r.cpu;
    c.esp=sp; c.ebp=bp; c.esi=vb; c.edx=24; c.eax=~val; c.last_icall=75;
    c.cf=1; c.zf=1; c.top=3; c.xmm[3].u[0]=~vb;
    W32(bp+48,0xf0020123); W32(bp+44,5); W16(bp+10,53);
    W32(0x20400,0x80001);
    if(vb){ W32(vb,val); W32(vb+20,0x20400); }
    if(old && old!=vb){ W32(old,val); W32(old+20,0x20400); }
    W32(slot,old);
    fn(c,g_base);
    assert(c.esp==sp && !c.eax && tr.sync==1 && tr.drawn==!(flags&8));
    r.state=g_state; r.trace=tr; r.icalls=calls; r.freed=drops;
    return r;
}
static double bench(X86Func* fn){
    flags=0; run(fn,stack+256,mesh,a,b,0x180001);
    X86Context c{}; c.ebp=mesh; c.esp=sp;
    auto start=std::chrono::steady_clock::now();
    constexpr unsigned N=300000;
    for(unsigned i=0;i<N;i++){
        c.esi=(i&1)?a:b; c.edx=24;
        fn(c,g_base);
    }
    assert(R32(a)==0x200001 && R32(b)==0x100001 && tr.drawn==N+1 && !calls);
    return std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-start).count()/N;
}
int main(){
    g_base=(uint8_t*)VirtualAlloc(nullptr,1ull<<32,MEM_RESERVE,PAGE_NOACCESS);
    assert(g_base);
    for(auto p:pages) assert(VirtualAlloc(g_base+p,4096,MEM_COMMIT,PAGE_READWRITE));
    uint8_t saved[std::size(pages)][4096];
    unsigned tests=0,guest=0,freed=0;
    auto check=[&](unsigned pos,unsigned bp,unsigned vb,unsigned old,unsigned val){
        auto x=run(Prior26,pos,bp,vb,old,val);
        for(unsigned i=0;i<std::size(pages);i++) std::memcpy(saved[i],g_base+pages[i],4096);
        auto y=run(THPSStreamDraw17,pos,bp,vb,old,val);
        assert(!std::memcmp(&x.cpu,&y.cpu,sizeof(x.cpu)));
        assert(!std::memcmp(&x.state,&y.state,sizeof(x.state)));
        assert(!std::memcmp(&x.trace,&y.trace,sizeof(x.trace)));
        assert(x.icalls==y.icalls && x.freed==y.freed);
        for(unsigned i=0;i<std::size(pages);i++) assert(!std::memcmp(saved[i],g_base+pages[i],4096));
        ++tests; guest+=y.icalls; freed+=y.freed;
    };
    for(flags=0;flags<16;flags++){
        unsigned pos=stack+256+flags;
        for(unsigned val:{0x180001u,0x80000u,0xd0000u,0x50000u,0xfff80000u}){
            for(unsigned bp:{mesh,0x07ffffccu,0x07ffffcdu,0x0bffffe0u,0xf0020200u})
                for(unsigned old:{0u,b,a,0x80020903u,0x08020903u,0xf0020903u})
                    check(pos,bp,a,old,val);
            check(pos,mesh,0,b,val);
            check(pos,mesh,0x08020801u,b,val);
            check(pos,mesh,0x80020801u,b,val);
            check(0x20700,mesh,a,b,val);
            check(0xd4000014,mesh,a,b,val);
        }
        for(unsigned old:{a-1,a+1,slot,slot-8,mesh+44,pos-28,pos-24})
            check(pos,mesh,a,old,0x180001);
        for(unsigned vb:{slot,slot-8,mesh+44,pos-28,pos-24}) check(pos,mesh,vb,b,0x180001);
    }
    assert(guest && freed);
    double x[9],y[9];
    for(int i=0;i<9;i++){
        if(i&1){y[i]=bench(THPSStreamDraw17); x[i]=bench(Prior26);}
        else {x[i]=bench(Prior26); y[i]=bench(THPSStreamDraw17);}
    }
    std::sort(x,x+9); std::sort(y,y+9);
    std::printf("PASS %u pairs, %u guest calls, %u frees, host median %.2f -> %.2f ns\n",
                tests,guest,freed,x[4],y[4]);
    VirtualFree(g_base,0,MEM_RELEASE);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-bind26-") as tmp:
    exe = Path(tmp) / "probe.exe"
    subprocess.run(["g++", "-std=c++20", "-O3", "-fno-strict-aliasing", "-Iwork/runtime",
                    "-Iwork/generated", "-x", "c++", "-", "-o", exe], input=cpp.encode("ascii"), check=True)
    subprocess.run([exe], check=True, timeout=30)
