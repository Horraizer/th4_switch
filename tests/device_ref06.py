"""Compare 4928 internal references to CallGuest and the translated bodies."""
from pathlib import Path
import os
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
guest = Path("work/generated/x86_recomp.88.cpp").read_text("ascii")
dispatch = Path("work/runtime/cpu/dispatch.cpp").read_text("ascii")
d3d = Path("work/runtime/xdk/d3d8.cpp").read_text("ascii")
assert "TryDeviceRef<true>" in d3d and "TryDeviceRef<false>" in d3d
for f in ("work/test/d3d8.cpp", "work/runtime/xdk/d3d8.cpp"):
    assert Path("tools/device_ref06.inc").read_text("ascii") in Path(f).read_text("ascii")


def block(text, start, end):
    pos = text.index(start)
    return text[pos:text.index(end, pos)]


def body(address):
    return block(guest, "X86_FUNC(__imp__sub_" + address + ")", "X86_WEAK_FUNC(sub_" + address + ",")


src = r"""
#include "xdk/hle.h"
#include <array>
#include <cstdio>
#include <chrono>
#include <cassert>
using namespace kernel;
namespace kernel { uint8_t* g_base; }
static uint32_t drops, calls;
X86_FUNC(sub_00116030) {
    ++drops;
    X86_MEM32(32) ^= X86_MEM32(ctx.esp+4);
    ctx.esp += 8;
}
""" + body("00116110") + body("001162A0") + r"""
void x86_icall(X86Context& ctx, uint8_t* base, uint32_t target) {
    ++calls;
    ctx.last_icall = target;
    if (target==0x116110) __imp__sub_00116110(ctx,base);
    else {
        assert(target==0x1162a0);
        __imp__sub_001162A0(ctx,base);
    }
}
namespace kernel {
""" + block(dispatch, "uint32_t CallGuest(X86Context&", "}  // namespace kernel") + "}\n" + \
    block(d3d, "// Fast device references", "void Walk(uint32_t end);") + r"""
using Ram = std::array<uint8_t, 4096>;
static void original(X86Context& ctx, bool add, unsigned p) {
    if (!p) return;
    if(add) GUEST_CALL(D3D_InternalAddRef,ctx,{p});
    else GUEST_CALL(D3D_InternalRelease,ctx,{p});
}
static void current(X86Context& ctx, bool add, unsigned p) {
    if(add) AddRef(ctx,p);
    else Release(ctx,p);
}
int main() {
    unsigned tests=0,fast=0,frees=0;
    Ram a{},b{};
    static_assert(HAS_D3D_InternalAddRef && HAS_D3D_InternalRelease);
    for (unsigned i=0; i<8192; ++i) {
        X86Context x{},y{};
        x.esp=2048;
        x.esi=128;
        x.last_icall=i;
        x.eax=~i;
        x.ecx=i*23;
        x.zf=i&1;
        x.cf=(i>>1)&1;
        x.top=i%8;
        std::memcpy(&y,&x,sizeof(x));
        bool add=i&1;
        uint32_t common=(((i>>1)&15)<<19) | (((i>>5)&7)<<16) | ((i&256)?0:3);
        unsigned p=i<4096?512:(i<4352?0:2032+(i%20));
        a.fill(0);
        g_base=a.data();
        W32(p,common);
        W32(p+20,i&512?128:0);
        W32(128,i&1024?0x80000:0x80001);
        b=a;
        drops=calls=0;
        original(x,add,p);
        auto expected=drops;
        drops=calls=0;
        g_base=b.data();
        current(y,add,p);
        assert(!std::memcmp(&x,&y,sizeof(x)) && a==b && expected==drops);
        if (p && !calls) ++fast;
        frees+=drops;
        ++tests;
    }
    assert(fast>3000 && frees>0);
    std::printf("PASS %u references, %u direct, %u releases incl parent, stack overlap\n",tests,fast,frees);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-ref06-") as tmp:
    exe = Path(tmp) / "reference.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-fno-strict-aliasing",
                    "-Iwork/runtime", "-Iwork/generated", "-x", "c++", "-", "-o", exe],
                   input=src.encode("ascii"), check=True)
    subprocess.run([exe], check=True, timeout=20)
