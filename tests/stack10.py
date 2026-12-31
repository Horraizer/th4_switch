"""Compare each optimized draw stack sequence with its original private translation."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, str(Path("tools").resolve()))
import stack10

header = Path("tools/stack10.h").read_bytes()
assert Path("work/generated/stack10.h").read_bytes() == header
pairs = []
example = None
for unit, sites in stack10.SITES.items():
    text = Path(f"work/generated/x86_recomp.{unit}.cpp").read_text("ascii")
    assert stack10.overlay(unit, text) == text
    original = stack10.original(text)
    assert stack10.overlay(unit, original) == text
    assert len(stack10.GROUP.findall(text)) == sum(map(len, sites.values()))
    for before, after in stack10.GROUP.findall(text):
        # Stop at the call. Verify its target and compare the entire guest
        # context and stack at the point where the callee reads them.
        call = r"sub_[0-9A-F]{8}\(ctx, base\);"
        assert re.findall(call, before) == re.findall(call, after)
        if "(ctx.edx)" in before and "X86_PUSH32(v)" in before:
            example = before
        pairs.append((re.sub(call, "", before), re.sub(call, "", after)))

assert len(pairs) == 16
for bad in ("ctx.esp", "X86_MEM32(ctx.esi)", "ctx.ecx++"):
    code = example.replace("(ctx.edx)", "(" + bad + ")", 1)
    try:
        stack10.convert(code, len(code.splitlines()) // 2)
    except ValueError:
        continue
    raise AssertionError("Unsafe stack operand accepted")

src = r"""
#include "stack10.h"
#include <windows.h>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <random>
#include <vector>
"""
for i, (before, after) in enumerate(pairs):
    src += f"X86_FUNC(before{i}) {{\n{before}}}\nX86_FUNC(after{i}) {{\n{after}}}\n"
src += "struct Pair { X86Func *before, *after; } pairs[] = {\n"
src += "".join(f"    {{before{i}, after{i}}},\n" for i in range(len(pairs)))
src += r"""};

int main(int argc, char**) {
    // Reserve address space, commit only pages touched by the probe.
    auto reserve = [] {
        auto* p = static_cast<uint8_t*>(VirtualAlloc(nullptr, 1ull<<32, MEM_RESERVE, PAGE_NOACCESS));
        assert(p);
        return p;
    };
    auto* a = reserve();
    auto* b = reserve();
    std::mt19937 rng(4928);
    unsigned cases = 0;
    for (uint32_t edge : {0x100000u,0x4000000u,0x8000000u,0xc000000u,0x80000000u,
                          0x84000000u,0xf0000000u,0xf4000000u,0x8040000u,0xf0040000u,0u}) {
        std::vector<uint32_t> pages;
        for (int i = -12; i < 12; ++i) {
            auto page = thps_va(edge + 4*i) & ~4095u;
            if (std::find(pages.begin(),pages.end(),page) != pages.end()) continue;
            pages.push_back(page);
            for (auto* p : {a,b})
                assert(VirtualAlloc(p+page,4096,MEM_COMMIT,PAGE_READWRITE));
        }
        for (auto pair : pairs) {
            for (int k = 0; k < 256; ++k) {
                X86Context u{}, v{};
                u.eax = rng(); u.ebx = rng(); u.ecx = rng(); u.edx = rng();
                u.esi = rng(); u.edi = rng(); u.ebp = rng();
                u.esp = edge + 4*(k%17 - 8);
                std::memcpy(&v, &u, sizeof(u));
                for (int i = -10; i < 10; ++i) {
                    uint32_t val = rng(), off = thps_va(edge + 4*i);
                    std::memcpy(a+off, &val, 4);
                    std::memcpy(b+off, &val, 4);
                }
                pair.before(u, a);
                pair.after(v, b);
                assert(!std::memcmp(&u, &v, sizeof(u)));
                for (auto page : pages) assert(!std::memcmp(a+page, b+page, 4096));
                ++cases;
            }
        }
    }
    std::printf("PASS %zu draw stack groups, %u state and memory comparisons\n",std::size(pairs),cases);
    if (argc > 1) {
        auto bench = [&](bool fast) {
            X86Context ctx{};
            auto begin = std::chrono::steady_clock::now();
            for (unsigned k = 0; k < 200000; ++k) {
                for (auto pair : pairs) {
                    ctx.esp = 0x100000;
                    ctx.edx = k;
                    (fast ? pair.after : pair.before)(ctx, a);
                }
            }
            return std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-begin).count()
                   / (200000 * std::size(pairs));
        };
        for (int i = 0; i < 5; ++i) {
            double x = bench(false), y = bench(true);
            std::printf("Host ns/group original %.2f grouped %.2f\n", x, y);
        }
    }
    VirtualFree(a, 0, MEM_RELEASE);
    VirtualFree(b, 0, MEM_RELEASE);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-stack10-") as tmp:
    exe = Path(tmp) / "stack.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-fno-strict-aliasing", "-Iwork/runtime",
                    "-Iwork/generated", "-x", "c++", "-", "-o", exe], input=src.encode("ascii"), check=True)
    subprocess.run([exe, *sys.argv[1:]], check=True, timeout=30)
