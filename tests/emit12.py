"""Compare the actual 4928 quad writer with its guarded translation."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import emit12 as patch

unit = Path("work/generated/x86_recomp.20.cpp").read_text("ascii")
raw = patch.original(unit)
assert raw != unit and patch.overlay(raw, str.replace) == patch.overlay(unit, str.replace) == unit
old = patch.span(raw)
new = patch.guarded(old)
assert unit.count(new) == 4
for bad in (raw.replace(old, old + "bad", 1), unit.replace("auto* stack12", "bad", 1)):
    assert bad not in (raw, unit)
    try:
        patch.overlay(bad, str.replace)
    except ValueError:
        continue
    raise AssertionError("Accepted changed quad writer")


def writer(name, code):
    return "static void " + name + """(X86Context& ctx, uint8_t* base) {
    X86_LOAD_FLAGS();
    uint32_t ca=0,cb=0;
""" + code + """
    X86_SAVE_FLAGS();
}
"""


cpp = r"""
#include "cpu/x86_ops.h"
#include <windows.h>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstring>
""" + writer("prior", old) + writer("current", new) + r"""
int main() {
    auto reserve=[]{
        return (uint8_t*)VirtualAlloc(nullptr,1ull<<32,MEM_RESERVE,PAGE_NOACCESS);
    };
    auto* a=reserve();
    auto* b=reserve();
    assert(a && b);
    const uint32_t pages[]={0x10000,0x11000,0x07fff000,0x80000000,0x80010000,
                            0x83fff000,0x0c000000,0xfffff000,0};
    for(auto* p:{a,b}) for(auto page:pages)
        assert(VirtualAlloc(p+page,4096,MEM_COMMIT,PAGE_READWRITE));
    unsigned count=0;
    uint32_t seed=123;
    for(auto sp:{0x10040u,0x80010040u,0x07fffef8u,0x07ffff80u,0x0bffff80u,0xffffff80u})
        for(auto ptr:{0x11080u,sp+48,0xf0010080u,0x07ffffa0u,0x07ffffd0u,0x0bffffd0u,0xffffffd0u})
            for(unsigned i=0;i<64;++i){
                for(auto page:pages){
                    for(unsigned n=0;n<4096;n+=4) {
                        seed=1664525u*seed+1013904223u;
                        const float f=(int32_t)seed * 0.00001f;
                        std::memcpy(a+page+n,&f,4);
                    }
                    std::memcpy(b+page,a+page,4096);
                }
                X86Context c{},d{};
                c.eax=seed; c.ebx=seed>>7; c.edx=~i; c.edi=i*127;
                c.esp=sp; c.esi=ptr; c.top=i%8;
                c.fcw=(((i>>3)&3)<<8)|127;
                c.cf=i&1; c.zf=(i>>1)&1; c.pf=(i>>2)&1;
                std::memcpy(&d,&c,sizeof(c));
                prior(c,a); current(d,b);
                assert(c.esi==ptr+72 && !std::memcmp(&c,&d,sizeof(c)));
                for(auto page:pages) assert(!std::memcmp(a+page,b+page,4096));
                ++count;
            }
    printf("PASS %u quad comparisons, x87, flags, aliases, bank edges and wrap\n",count);
    double results[2][7];
    for(unsigned r=0;r<7;++r) for(unsigned k=0;k<2;++k){
        unsigned mode=(r+k)&1;
        auto fn=mode?current:prior;
        X86Context ctx{};
        ctx.fcw=127;
        for(unsigned n=0;n<4096;n+=4){
            const float f=0.01f*n;
            std::memcpy(a+0x10000+n,&f,4);
        }
        auto now=std::chrono::steady_clock::now;
        auto start=now();
        for(unsigned j=0;j<50000;++j) {
            ctx.esp=0x10040;
            ctx.esi=0x11080;
            fn(ctx,a);
        }
        results[mode][r]=std::chrono::duration<double,std::nano>(now()-start).count()/50000;
    }
    for(auto& result:results)std::sort(result,result+7);
    printf("Host ns/quad original %.2f guarded %.2f\n",results[0][3],results[1][3]);
}
"""
with tempfile.TemporaryDirectory(prefix="emit12-") as tmp:
    exe = Path(tmp) / "probe.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-fno-strict-aliasing", "-ffp-contract=off",
                    "-Iwork/runtime", "-Iwork/generated", "-x", "c++", "-", "-o", exe],
                   check=True, input=cpp.encode("ascii"))
    subprocess.run([exe], check=True, timeout=40)
