"""Exercise generated indirect calls with and without guest continuations."""
import os
from pathlib import Path
import re
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
d = Path("work/runtime/cpu/dispatch.cpp").read_text("ascii")
game = Path("work/generated/x86_func_mapping.cpp").read_text("ascii")
assert re.search(r"const uint32_t X86Continuations\[\] = \{\s*0,\s*\};", game)


def part(start,end):
    i = d.index(start)
    return d[i:d.index(end,i)]


src = r"""
#include "cpu/x86_ops.h"
#include <cassert>
#include <cstdio>
#include <mutex>
#include <vector>
#define LOGI(...)
#define LOGE(...)
static void direct(X86Context& ctx,uint8_t*) {ctx.eax++;}
const X86FuncMapping X86FuncMappings[]={{0x11000,direct},{0x11345,direct},{0x11fff,direct},{0,nullptr}};
const uint32_t X86CodeBase=0x11000,X86CodeEnd=0x12000;
#ifdef TEST_CONTINUATIONS
const uint32_t X86Continuations[]={0x11345,0};
#else
const uint32_t X86Continuations[]={0};
#endif
void x86_kernel(X86Context& ctx,uint8_t*,uint32_t n) {ctx.edx=n;}
namespace kernel { uint32_t R32(uint32_t x){return x;} }
[[noreturn]] void x86_trap(X86Context&,uint32_t pc,const char*) {throw pc;}
""" + part("std::vector<X86Func*> g_table;", "struct Export {") + part(
    "constexpr uint32_t kKernelThunkBase", "void x86_kernel(") + r"""
int main(){
    dispatch::Init();
    assert(g_continuation.empty()==!X86Continuations[0]);
    X86Context ctx{};
    ctx.esp=0x330;
    x86_icall(ctx,nullptr,0x11000);
    x86_icall(ctx,nullptr,0x11fff);
    assert(ctx.last_icall==0x11fff && ctx.eax==2);
    bool jumped=false;
    try {x86_icall(ctx,nullptr,0x11345);}
    catch(const X86Resume& r){
        jumped=true;
        assert(r.target==0x11345 && r.esp==ctx.esp && ctx.last_icall==r.target);
        ctx.esp=0;
        x86_resume(ctx,nullptr,r);
    }
    assert(jumped==bool(X86Continuations[0]) && ctx.esp==0x330 && ctx.eax==3);
    auto addr=dispatch::HostThunk(direct);
    x86_icall(ctx,nullptr,addr);
    assert(ctx.eax==4 && ctx.last_icall==addr);
    x86_icall(ctx,nullptr,dispatch::KernelThunkAddress(118));
    assert(ctx.edx==118);
    for(unsigned bad:{0x10fffu,0x11800u,0x12000u}){
        try {x86_icall(ctx,nullptr,bad); assert(false);}
        catch(unsigned v){assert(v==ctx.esp);}
    }
    printf("PASS direct/host/kernel calls, gap and boundary traps, continuation=%d\n",jumped);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-dispatch12-") as tmp:
    exe = Path(tmp) / "test.exe"
    for flags in ([], ["-DTEST_CONTINUATIONS"]):
        subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", *flags,
                        "-x", "c++", "-", "-o", str(exe)], input=src.encode("ascii"), check=True)
        subprocess.run([exe], cwd=tmp, timeout=15, check=True)
