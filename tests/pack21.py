"""Reconstruct every stack group and compare the ordered words and call PC."""
from collections import Counter
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import pack21

counts = Counter()
group = re.compile(r"^\t\{ // stack group 21\n(.*?)^\t\}\n", re.M | re.S)
push = re.compile(r"\t\tthps::stack::Push<([34])>\(ctx, base, (.+)\);")
pop = re.compile(r"\t\tauto w = thps::stack::Pop<([34])>\(ctx, base\);")
op = r"(?:ctx\.e[abcd]x|ctx\.e[sd]i|ctx\.ebp)"
comment = re.compile(r"^\t// [A-F0-9]{8} (?:push|pop|call) .*\n", re.M)


def expand(match):
    lines = match[1].splitlines()
    target = push.fullmatch(lines[0])
    new = []
    if target:
        values = target[2].split(", ")
        assert len(values) == int(target[1]) and len(lines) <= 2
        counts["push", len(values)] += 1
        if len(lines) == 2:
            assert re.fullmatch(r"\t\tsub_[A-F0-9]{8}\(ctx, base\);", lines[1])
            counts["call", 1] += 1
            call = "\tX86_PUSH32(" + values.pop(0) + "); " + lines[1].strip()
        for value in reversed(values):
            assert re.fullmatch(op + r"|0x[A-F0-9]+u", value)
            new.append("\t{ uint32_t v = (uint32_t)(%s); X86_PUSH32(v); }" % value)
        if len(lines) == 2:
            new.append(call)
    else:
        target = pop.fullmatch(lines[0])
        assert target and len(lines) == int(target[1]) + 1
        counts["pop", len(lines)-1] += 1
        for i, line in enumerate(lines[1:]):
            dst = line.split(" = ")[0].strip()
            assert re.fullmatch(op, dst)
            assert line == "\t\t%s = w.data[%d];" % (dst, i)
            new.append("\t{ uint32_t v = X86_MEM32(ctx.esp); ctx.esp += 4; %s = (uint32_t)(v); }" % dst)
    return "\n".join(new) + "\n"


def check(raw, packed):
    if not raw.startswith('#include "stack10.h"\n'):
        packed = packed.removeprefix('#include "stack10.h"\n')
    assert comment.sub("", group.sub(expand, packed)) == comment.sub("", raw)


original = Path("work/generated")
packed = Path("work/packed21")
mapping = "x86_func_mapping.cpp"
assert (original/mapping).read_bytes() == (packed/mapping).read_bytes()
for i in range(128):
    name = f"x86_recomp.{i}.cpp"
    raw = (original/name).read_text("ascii")
    code = (packed/name).read_text("ascii")
    assert pack21.pack(raw) == code
    check(raw, code)
    assert code.count(pack21.MARK) == len(group.findall(code))
assert all(counts[k, n] for k in ("push", "pop") for n in (3, 4))
assert counts["call", 1]
print("PASS 128 units, reconstructed operands", sorted(counts.items()))

# Negative controls: do not combine across labels, hooks, memory reads,
# post-increments, ESP-dependent words or indirect calls.
a = "\t// 00012340 push eax\n\t{ uint32_t v = (uint32_t)(ctx.eax); X86_PUSH32(v); }\n"
b = a.replace("eax", "edi")
for unsafe in ("ctx.esp", "ctx.ebx++", "X86_MEM32(ctx.edi)"):
    src = a + b.replace("ctx.edi", unsafe) + a + b
    assert pack21.pack(src) == src
for middle in ("loc_00012350:\n", "\tX86_BARRIER();\n", "\tFoo(ctx);\n",
               "\t// 00012345 call eax\n\tX86_PUSH32(0x12346u); x86_icall(ctx, base, ctx.eax);\n"):
    assert pack21.pack(a + middle + a + b) == a + middle + a + b
assert pack21.pack(a+b) == a+b
for size in range(3, 24):
    src = a*(size-1) + b
    check(src, pack21.pack(src))
good = pack21.pack(a+a+b)
try:
    check(a+a+b, good.replace("ctx.edi, ctx.eax", "ctx.eax, ctx.edi"))
except AssertionError:
    pass
else:
    raise AssertionError("reversed push order went undetected")

cpp = r"""
#include "stack10.h"
#include <windows.h>
#include <cassert>
#include <cstdio>
#include <random>
#include <set>

template<unsigned N> void run(uint32_t low, uint8_t* a, uint8_t* b, std::mt19937& rng) {
    std::set<size_t> pages;
    for(unsigned i=0;i<N;i++) {
        const uint32_t offset=thps_va(low+4*i);
        pages.insert(offset & ~4095u);
        pages.insert((size_t(offset)+3) & ~size_t(4095));
    }
    for(auto page:pages) for(auto base:{a,b}) {
        assert(VirtualAlloc(base+page,4096,MEM_COMMIT,PAGE_READWRITE));
        memset(base+page,0x4f,4096);
    }
    X86Context x{}, y{};
    x.esp=y.esp=low+4*N;
    uint32_t v[4]; for(auto& word:v) word=rng();
    for(unsigned i=N;i--;) {
        x.esp-=4;
        memcpy(a+thps_va(x.esp),v+i,4);
    }
    thps::stack::Push<N>(y,b,v[0],v[1],v[2],v[3]);
    assert(!memcmp(&x,&y,sizeof(x)));
    for(auto page:pages) assert(!memcmp(a+page,b+page,4096));
    const auto words=thps::stack::Pop<N>(y,b);
    for(unsigned i=0;i<N;i++) {
        uint32_t value;
        memcpy(&value,a+thps_va(x.esp),4);
        assert(value==words.data[i]);
        x.esp+=4;
    }
    assert(!memcmp(&x,&y,sizeof(x)));
}
int main() {
    auto alloc=[] {return static_cast<uint8_t*>(VirtualAlloc(nullptr,(1ull<<32)+65536,MEM_RESERVE,PAGE_NOACCESS));};
    auto *a=alloc(), *b=alloc(); assert(a && b);
    std::mt19937 rng(194);
    for(uint32_t bank=0;bank<64;bank++) for(int i=-20;i<=20;i++) {
        const uint32_t low=(bank<<26)+i;
        run<3>(low,a,b,rng); run<4>(low,a,b,rng);
    }
    puts("PASS 5248 groups including unaligned, both mirrors, all banks and wrap");
}
"""
with tempfile.TemporaryDirectory(prefix="stack21-") as tmp:
    exe = Path(tmp, "run.exe")
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-Iwork/generated",
                    "-x", "c++", "-", "-o", exe], input=cpp.encode("ascii"), check=True)
    subprocess.run([exe], check=True)
