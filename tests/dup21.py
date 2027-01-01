"""Experiment only. Compare distinct entries to forced private tail forwards."""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import dup21

nx = dup21.compiler()
groups = dup21.census(nx)
assert len(groups) == 8 and sum(len(names) for _, names in groups) == 24
rows = []
code = ['#include "x86_recomp_shared.h"\n#include "stack10.h"\n']
cases = {mode: code.copy() for mode in ('old', 'new')}
for unit, names in groups:
    text = (dup21.GEN / f"x86_recomp.{unit}.cpp").read_text("ascii")
    for name in names:
        start = f"X86_FUNC(__imp__sub_{name}) {{\n"
        assert text.count(start) == 1
        body = text.split(start)[1].split("\n}\n")[0]
        stripped = re.sub(r"^\t// [0-9A-F]{8} [^\n]*\n", "", body, flags=re.M)
        if name == names[0]:
            key = stripped
        assert stripped == key
        call = body if name == names[0] else f"    new_{names[0]}(ctx, base);"
        for prefix, source in (("old", body), ("new", call)):
            code.append(f'extern "C" __attribute__((noinline)) void {prefix}_{name}'
                        f'(X86Context& __restrict ctx, uint8_t* base) {{\n{source}\n}}\n')
            entry = code[-1].replace(prefix + "_", "__imp__sub_")
            if prefix == "old":
                entry = entry.replace("__attribute__((noinline)) ", "")
            cases[prefix].append(entry + f"X86_WEAK_FUNC(sub_{name}, __imp__sub_{name})\n")
        rows.append(f"{{old_{name},new_{name},{int(unit == 96 and name != names[0])}}}")
probe = "".join(code)
host = probe + r"""
#include <algorithm>
#include <cassert>
#include <cstdio>
#include <chrono>
#include <vector>
struct Row { X86Func *a,*b; bool timed; };
Row rows[] = {
""" + ",\n".join(rows) + r"""
};
X86_FUNC(sub_0001D920){
    uint32_t pc=X86_MEM32(ctx.esp);
    assert(pc==0x174e3 || pc==0x174e9);
    ctx.last_icall=pc;
    ctx.esp+=4;
}
X86_FUNC(sub_00017520){ assert(ctx.last_icall==0x174e9);ctx.esp+=4; }
X86_FUNC(sub_0010F9DF){ ctx.esp+=4; }
void x86_icall(X86Context& ctx,uint8_t*,uint32_t target){
    assert(!target);ctx.last_icall=target;
}
int main(){
    std::vector<uint8_t> x(2<<20),y;
    unsigned seed=17;
    auto next=[&]{return seed=1664525u*seed+1013904223u;};
    for(auto& v:x)v=next()>>24;
    y=x;
    for(auto& r:rows){
        for(auto& t:rows) if(&r!=&t) assert(r.a!=t.a && r.b!=t.b);
        for(unsigned i=0;i<16;i++){
            X86Context a{},b{};
            for(size_t j=0;j<sizeof(a);j++)reinterpret_cast<uint8_t*>(&a)[j]=next()>>24;
            a.host=nullptr;a.top=i&7;a.esp=0x4000+4*i;a.edi=0x6000;a.ebx=0x8000;
            uint32_t n=i%9;
            std::memcpy(x.data()+a.edi+0x1e4,&n,4);
            std::memcpy(y.data()+a.edi+0x1e4,&n,4);
            std::memcpy(&b,&a,sizeof(a));
            r.a(a,x.data());r.b(b,y.data());
            assert(!std::memcmp(&a,&b,sizeof(a)) && x==y);
        }
    }
    puts("PASS distinct entries, context, flags, x87, guest stack, return PCs and RAM");
    double ns[2][7];
    for(unsigned i=0;i<7;i++)for(unsigned k=0;k<2;k++){
        unsigned mode=(i+k)&1;
        X86Context c{};
        using Clock=std::chrono::steady_clock;
        unsigned calls=0;
        auto begin=Clock::now();
        for(auto& r:rows) if(r.timed){
            auto fn=mode?r.b:r.a;
            for(unsigned j=0;j<200000;j++)fn(c,x.data());
            calls+=200000;
        }
        ns[mode][i]=std::chrono::duration<double,std::nano>(Clock::now()-begin).count()/calls;
        assert(calls==2000000 && c.esp==calls*4);
    }
    for(auto& t:ns)std::sort(t,t+7);
    printf("Unit 96 duplicate median ns/call %.3f -> %.3f\n",ns[0][3],ns[1][3]);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-dup21-") as d:
    env = dict(os.environ, TEMP=d, TMP=d, TMPDIR=d)
    exe = Path(d)/"test.exe"
    obj = Path(d)/"size.o"
    nm = nx[0].replace("g++", "nm")
    for mode, parts in cases.items():
        subprocess.run([*nx, "-ffunction-sections", "-x", "c++", "-", "-c", "-o", obj],
                       input="".join(parts).encode("ascii"), check=True, env=env)
        syms = subprocess.check_output([nm, "-S", obj], env=env).decode("ascii")
        sizes = re.findall(r" ([0-9a-f]+) T __imp__sub_[A-F0-9]{8}\b", syms)
        assert len(sizes) == len(rows)
        print(mode, sum(int(x, 16) for x in sizes), "AArch64 entry bytes")
    subprocess.run(["g++", *dup21.FLAGS.split(), "-Iwork/runtime", "-Iwork/generated",
                    "-x", "c++", "-", "-o", exe], input=host.encode("ascii"), check=True, env=env)
    subprocess.run([exe], cwd=d, env=env, check=True, timeout=25)
