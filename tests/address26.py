"""Exercise the prepared guest translation for every 32-bit address."""
import os
from pathlib import Path
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
ops = Path("work/runtime/cpu/x86_ops.h").read_text("ascii")
a = ops.index("struct alignas(64) ThpsBankDelta26 {")
alias = ops[a:ops.index("#define X86_MEM8", a)]
assert alias.count("THPS_REFERENCE_ADDRESS26") == 1
assert ops.count("thps_va(uint32_t a)") == 1

src = r"""
#include <cstdint>
#include <cstdio>
namespace fast {
""" + alias + r"""
}
namespace previous {
#define THPS_REFERENCE_ADDRESS26
""" + alias + r"""
#undef THPS_REFERENCE_ADDRESS26
}
static_assert(fast::thps_va(0x0bffffffu) == 0x83ffffffu);
static_assert(fast::thps_va(0x0c000000u) == 0x0c000000u);
static_assert(fast::thps_va(0xf0000000u) == 0x80000000u);
static_assert(fast::thps_va(0xffffffffu) == 0xffffffffu);

int main() {
    if (uintptr_t(&fast::thps_bank_delta26) % 64 != 0) return 3;
    uint32_t bad = 0;
    uint32_t v = 0;
    do {
        // Interleave banks so both aliases and their boundaries keep
        // appearing throughout the run. An odd step spans the full word.
        uint32_t expected = previous::thps_va(v);
        uint32_t actual = fast::thps_va(v);
        bad |= actual ^ expected;
        v += 0x9e3779b9u;
    } while (v);
    if (bad) {
        std::printf("address mismatch mask %08x\n", unsigned(bad));
        return 2;
    }
    std::puts("PASS all 4294967296 guest addresses and alignment");
}
"""
with tempfile.TemporaryDirectory() as folder:
    for negative in (False, True):
        path = Path(folder, "address26.cpp")
        exe = path.with_suffix(".exe")
        code = src
        if negative:
            # Wrong value in a bank that no static assertion covers.
            mark = "bytes[2] = 32 - 2;"
            assert code.count(mark) == 2
            code = code.replace(mark, mark + " bytes[52] = 1;", 1)
            code = code.replace("uint32_t v = 0;", "uint32_t v = 0xd0000000u;")
            code = code.replace("while (v);", "while (v && !bad);")
        path.write_bytes(code.encode("ascii"))
        subprocess.run(["g++", "-std=c++20", "-O3", str(path), "-o", str(exe)], check=True)
        r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=120)
        if negative:
            assert r.returncode == 2 and r.stdout.strip() == "address mismatch mask 04000000", r
            print("PASS D-stack bank mutation detected")
        else:
            assert r.returncode == 0 and r.stdout.startswith("PASS all 4294967296"), r
            print(r.stdout.strip())
