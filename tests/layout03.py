"""Exercise generated 4928 assembly using the general span walker as oracle."""
from pathlib import Path
import os
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
src = Path("work/test/vertex.cpp").read_text("ascii")
start = src.index("bool DrawStreamSpans(")
end = src.index("\n}", start) + 2
reference = src[start:end].replace("DrawStreamSpans(", "FullSpans(")
reference = reference[:reference.index("    if (!(s.vs_handle & 1))")] + reference[reference.index("    // per stream: its stride"):]
reference = reference.replace("const VertexShader* layout = PickLayout(s);", """
    VertexShader fresh;
    FvfInputs(s.vs_handle, fresh);
    const VertexShader* layout = (s.vs_handle & 1) ? s.vs.get() : &fresh;""")
source = r"""
#include <cassert>
#include <cstdio>
#include <cstring>
""" + src + "\nnamespace gpu {\n" + reference + r"""
}
namespace logx { void Write(Level, const char*, ...) {} }
static uint8_t ram[1 << 20];
namespace kernel { uint8_t* g_base = ram; }
namespace mem {
uint32_t VirtualFromPhysical(uint32_t a) { return a; }
bool IsCommitted(uint32_t a) { return a < sizeof(ram); }
}
using namespace gpu;
static unsigned visits;
void compare(State& s) {
    uint16_t indices[] = {5, 1, 3};
    for (int indexed : {0, 1}) {
        std::array<StreamSpan, 16> fast{}, slow{};
        IndexLimits a{}, b{};
        const uint8_t* ip = indexed ? reinterpret_cast<const uint8_t*>(indices) : nullptr;
        bool got = DrawStreamSpans(s, 5, 7, 3, ip, fast, &a);
        bool expected = FullSpans(s, 5, 7, 3, ip, slow, &b);
        assert(got == expected && a.lo == b.lo && a.hi == b.hi);
        for (size_t i=0; i<16; ++i)
            assert(fast[i].base == slow[i].base && fast[i].from == slow[i].from && fast[i].bytes == slow[i].bytes);
        ++visits;
    }
}
int main() {
    State s{};
    kernel::W32(36, 1024);
    kernel::W32(68, 4096);
    s.base_vertex = 3;
    for (uint32_t f = 0; f < 4096; f += 2) {
        for (uint32_t dims : {0U, 0x1b0000U, 0xe40000U}) {
            s.vs_handle = f | dims;
            VertexShader fresh;
            FvfInputs(s.vs_handle, fresh);
            assert(StreamZeroStride(s) == fresh.stream_stride[0]);
            for (uint32_t stride : {0U, 2U, 12U, 32U, 160U}) {
                s.streams[0] = {32, stride};
                compare(s);
            }
            s.streams[0] = {};
            compare(s);
        }
    }
    s.vs_handle = 1;
    assert(!StreamZeroStride(s));
    compare(s);
    auto v = std::make_shared<VertexShader>();
    s.vs = v;
    s.streams[0] = {32, 12};
    v->inputs[0] = {0, 0, 0x32};
    v->stream_stride[0] = 12;
    g_native_polygons = true;
    Assembled a;
    for (auto packed : {false,true,false,true}) {
        g_packed_strides = packed;
        for (uint32_t type : {0x31U,0x35U,0x34U}) {
            v->inputs[1] = {1, 0, type};
            const uint32_t width = type == 0x34 ? 3 : 6;
            v->stream_stride[1] = width;
            s.streams[1] = {64, width};
            compare(s);
            assert(Assemble(s, 5, 0, 3, nullptr, a));
            assert(a.vertex_count == 3 && a.regs == 3);
            if (packed) {
                assert(a.buffer_count == 2 && a.buffers[1].bytes == 3*width);
                assert(a.buffers[0].src == ram + 1024 && a.buffers[1].src == ram + 4096);
                assert(a.elements[1].format == (type==0x31 ? kFormatR16G16B16Snorm :
                      type==0x35 ? kFormatR16G16B16Sint : kFormatR8G8B8Unorm));
                assert((a.decode >> 4 & 15) == (type==0x35 ? kDecodeIntW1 : kDecodeW1));
            } else assert(!a.vertices.empty());
            if (type != 0x34) {
                s.streams[1].stride = 7;
                assert(Assemble(s, 5, 0, 3, nullptr, a) && !a.vertices.empty());
            }
            s.streams[1] = {};
            compare(s);
            assert(Assemble(s, 5, 0, 3, nullptr, a) && a.regs == 1);
        }
    }
    std::printf("PASS %u span comparisons, packed formats and missing streams\n", visits);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-layout-") as d:
    exe = Path(d) / "layout.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-x", "c++", "-", "-o", str(exe)],
                   input=source.encode("ascii"), check=True)
    subprocess.run([exe], check=True, timeout=15)
