"""Exercise the exact guest retirement guard and the installed scratch fills."""
from pathlib import Path
import os, subprocess, sys, tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import revert16

for unit, names in revert16.PINS.items():
    code = Path(f"work/generated/x86_recomp.{unit}.cpp").read_text("ascii")
    assert revert16.overlay(unit, code) == code
    for name in names:
        anchor = "X86_FUNC(__imp__sub_" + name + ")"
        try:
            revert16.overlay(unit, code.replace(anchor, anchor + " /* changed */"))
        except ValueError:
            pass
        else:
            raise AssertionError("Expected changed function rejection at " + name)
    if unit in revert16.FILLS:
        before, after, count = revert16.replacement(unit)
        assert code.count(after) == count
        assert revert16.overlay(unit, code.replace(after, before)) == code

device = Path("work/runtime/xdk/d3d8.cpp").read_text("ascii")
a = device.index("static bool ProjectionScratch16(")
b = device.index("HLE_STDCALL(D3D_KickOffAndWaitForIdle,", a)
assert "if (g_backend && ProjectionScratch16(ctx)) g_backend->FlushProjectionScratch();" in device[b:b+360]
assert "else if (g_backend) g_backend->Flush();" in device[b:b+360]
assert "virtual void FlushProjectionScratch() { Flush(); }" in Path("work/runtime/gpu/backend.h").read_text("ascii")

src = r"""
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "kernel/kernel.h"
#include <windows.h>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <vector>
namespace kernel { uint8_t* g_base = nullptr; }
using namespace kernel;
""" + device[a:b]
for unit in revert16.FILLS:
    src += f"void fill{unit}(X86Context& ctx, uint8_t* base) {{\n" + revert16.replacement(unit)[1] + "\n}\n"
src += r"""
int main(){
    auto base=static_cast<uint8_t*>(VirtualAlloc(nullptr,1ull<<32,MEM_RESERVE,PAGE_NOACCESS));
    assert(base);
    kernel::g_base=base;
    // Commit only the physical window ends, the continuation after each
    // alias and the handful of test pages for the descriptor and stack.
    for(uint32_t a:{0x80000000u,0x83ff0000u,0x84000000u,0x0c000000u,0xf4000000u,0xd0000000u})
        assert(VirtualAlloc(base+a,65536,MEM_COMMIT,PAGE_READWRITE));
    X86Context c{};
    uint32_t p=0x8000d000, sp=0xd0001000;
    c.esp=sp;
    c.esi=c.edi=c.ecx=p;
    W32(sp,0x3763a);
    W32(sp+12,p); W32(sp+16,0x44675); W32(sp+0x4c,p);
    W32(sp+0x90,0x80001000); W32(sp+0x44,0x80001000+72*3);
    W32(p,0xff10000c); W32(p+12,1);
    assert(ProjectionScratch16(c));
    for(auto r:{&c.esp,&c.esi,&c.ecx,&c.edi}){
        auto old=*r; *r=0;
        assert(!ProjectionScratch16(c)); *r=old;
    }
    for(auto addr:{sp,sp+12,sp+16,sp+0x4c,sp+0x90,sp+0x44,
                   p,p+12,p+0x18,p+0x30,p+0x34,p+0x38,p+0x84,p+0x88}){
        auto old=R32(addr); W32(addr,old^1);
        assert(!ProjectionScratch16(c)); W32(addr,old);
    }
    W32(sp+16,0x411c1); assert(!ProjectionScratch16(c));
    W32(sp+16,0x44675); W32(sp+0x44,0x80001000+72*114);
    assert(!ProjectionScratch16(c));
    W32(sp+0x44,0x80001000); assert(ProjectionScratch16(c));
    unsigned runs=0;
    auto run=[&](auto fn,unsigned count,uint32_t value){
        for(uint32_t bank:{0x08000000u,0x80000000u,0xf0000000u})
        for(unsigned mode=0;mode<7;++mode){
            X86Context a{};
            a.edi=bank+0x4000+(mode==1?1:0);
            a.ecx=count; a.eax=value;
            if(mode==2) a.edi=bank+0x04000000-count*2;
            if(mode==3) a.df=1;
            if(mode==4) a.eax^=0x100;
            if(mode==5) a.ecx=0;
            if(mode==6) a.ecx=count-1;
            X86Context b=a;
            std::vector<uint32_t> offsets{0x80000000u,0x83ff0000u,thps_va(bank+0x04000000u)};
            auto clear=[&](){for(auto off:offsets)std::memset(base+off,0x65,65536);};
            clear(); x86_rep_stos(a,base,4);
            std::vector<uint8_t> reference;
            for(auto off:offsets)reference.insert(reference.end(),base+off,base+off+65536);
            clear(); fn(b,base);
            assert(!std::memcmp(&a,&b,sizeof(a)));
            size_t i=0;
            for(auto off:offsets){assert(!std::memcmp(base+off,reference.data()+i,65536));i+=65536;}
            ++runs;
        }
    };
    run(fill19,2048,0);
    run(fill27,4096,0x03030303);
    assert(VirtualFree(base,0,MEM_RELEASE));
    std::printf("PASS projection caller, stream, resources, cursor and %u fill comparisons\n",runs);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-scratch16-") as tmp:
    exe = Path(tmp) / "probe.exe"
    subprocess.run(["g++","-std=c++20","-O2","-Iwork/runtime","-Iwork/generated","-x","c++","-","-o",exe],
                   input=src.encode("ascii"),check=True)
    subprocess.run([exe],check=True,timeout=15)
