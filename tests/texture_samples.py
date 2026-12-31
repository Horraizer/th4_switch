"""Compare the generated signature code with the pinned renderer's sample footprint."""
from pathlib import Path
import os
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])


def function(source, name):
    j = source.index(name)
    return source[j:source.index("\n}", j) + 2]


original = Path("refs/fnr/switch/gfx_common.h").read_text("utf-8-sig")
current = Path("work/switch/gfx_common.h").read_text("ascii")
hash_source = Path("work/runtime/gpu/shaders.cpp").read_text("ascii")
cpp = r"""
#include <cassert>
#include <cstdint>
#include <cstring>
#include <vector>
#include <cstdio>
#include "gpu/shaders.h"
std::vector<uint8_t> pixels((2u<<20)+64);
namespace kernel { static void* HostPtr(uint32_t at) { return pixels.data()+at; } }
namespace gpu {
""" + function(hash_source, "uint64_t Hash(")
for ns, source in (("old", original), ("updated", current)):
    cpp += "\nnamespace " + ns + " {\n"
    cpp += source[source.index("constexpr uint32_t kSigWholeMax"):source.index("uint64_t MemSig(")]
    cpp += function(source, "uint64_t MemSig(") + "\n" + function(source, "uint64_t MemSigSampled(")
    cpp += "\n}\n"
cpp += r"""
}
int main() {
    using namespace gpu;
    for (size_t i=0;i<pixels.size();i++) pixels[i] = uint8_t(i*17u ^ (i>>8));
    for (uint32_t n : {1, 4, 15, 16, 17, 63, 64, 65, 1023, 1024, 1025, 65535, 65536, 65537, 131072, 2097152})
        for (uint32_t off : {0,1,3,7,15,16}) {
            auto sig = old::MemSig(off,n);
            auto small = old::MemSigSampled(off,n);
            assert(sig == updated::MemSig(off,n));
            assert(small == updated::MemSigSampled(off,n));
            for (auto where : {0u, n/2, n-1}) {
                pixels[off+where] ^= 1;
                assert(old::MemSig(off,n) == updated::MemSig(off,n));
                assert(old::MemSigSampled(off,n) == updated::MemSigSampled(off,n));
                if (where==0 || where==n-1) {
                    assert(sig != updated::MemSig(off,n));
                    assert(small != updated::MemSigSampled(off,n));
                }
                pixels[off+where] ^= 1;
            }
        }
}
"""
with tempfile.TemporaryDirectory(dir="build") as d:
    exe = Path(d) / "samples.exe"
    subprocess.run(["g++", "-std=c++20", "-Iwork/runtime", "-O2", "-x", "c++", "-", "-o", str(exe)],
                   input=cpp.encode("ascii"), check=True)
    subprocess.run([exe], check=True, timeout=15)
print("PASS texture signatures, all lengths, alignments and content changes in the sample set")
