"""Exercise generated geometry and the queue's producer and consumer without a GPU."""
from pathlib import Path
import os
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
q = Path("work/runtime/gpu/render_thread.cpp").read_text("ascii")


def part(a, b):
    i = q.index(a)
    return q[i:q.index(b, i)]


vertex = Path("work/test/vertex.cpp").read_text("ascii")
probe = r"""
#include <cassert>
#include "gpu/geometry08.h"
#include <bit>
#include <mutex>
#include <cstring>
static unsigned scans;
""" + vertex.replace("IndexBounds IndexRange(const uint8_t* ip, uint32_t count) {",
    "IndexBounds IndexRange(const uint8_t* ip, uint32_t count) { ++scans;") + r"""
namespace logx { void Write(Level, const char*, ...) {} }
static uint8_t ram[2 << 20];
namespace kernel { uint8_t* g_base = ram; }
namespace mem {
uint32_t VirtualFromPhysical(uint32_t a) { return a; }
bool IsCommitted(uint32_t a) { return a < sizeof(ram); }
}
using namespace gpu;
""" + part("enum class Op :", "// grows without zeroing") + r"""
struct Batch { thps::GeometryBatch geometry; uint64_t id; std::vector<uint8_t> bytes; };
struct Probe {
    std::mutex m_;
    std::vector<Batch*> free_;
    Batch* cur_ = nullptr;
    uint64_t next_id_ = 0, perf_copied_ = 0, perf_copied_bytes_ = 0;
    State state_{};
    Assembled out;
    Probe* inner_ = this;
    void Draw(const State& s, uint32_t prim, uint32_t start, uint32_t n, const uint8_t* p) {
        assert(Assemble(s, prim, start, n, p, out));
    }
""" + part("    Batch* NewBatch() {", "    void ReadBack(") + r"""
    Cmd capture(uint16_t* ip, bool copy = true) {
        Cmd c{Op::Draw};
        c.a = 5; c.c = 3;
        if (ip) {
            c.d = 1;
            c.data = Put(ip, 6);
            ip[0] = 101; // The range must come from the recorded bytes.
        }
        if (copy) assert(CopyVertices(state_, c));
        return c;
    }
    void play(Cmd c) {
        const auto& b = *cur_;
        const auto* data = b.bytes.data() + c.data;
        switch (c.op) {
""" + part("            case Op::Draw:", "            case Op::Clear:") + r"""
        default: assert(false);
        }
        assert(!recorded_indices);
    }
};
int main() {
    Probe p;
    p.cur_ = p.NewBatch();
    auto& s = p.state_;
    s.vs_handle = 2;
    s.base_vertex = 1;
    s.streams[0] = {32, 12};
    kernel::W32(36, 1024);
    uint16_t ids[] = {4, 2, 3};
    auto* first = ram + 1024 + 3 * 12;
    std::memset(first, 7, 36);
    g_native_polygons = true;
    Cmd a = p.capture(ids);
    ids[0] = 4;
    Cmd b = p.capture(ids);
    assert(p.perf_copied_bytes_ == 36);
    first[35] = 8;
    ids[0] = 4;
    Cmd c = p.capture(ids);
    assert(p.perf_copied_bytes_ == 72);
    first[35] = 9;
    p.cur_->bytes.reserve(p.cur_->bytes.capacity() + 4096);
    for (auto cmd : {a,b,c}) {
        p.play(cmd);
        assert(p.out.index_count == 3 && p.out.base_vertex == -2);
        assert(p.out.buffers[0].bytes == 36 && p.out.buffers[0].src[35] == (cmd.size == c.size ? 8 : 7));
    }
    assert(scans == 3);
    g_native_polygons = false;
    p.play(a);
    assert(p.out.vertex_count == 3 && scans == 3);
    g_native_polygons = true;
    ids[0] = 4;
    p.play(p.capture(ids, false));
    assert(scans == 4 && p.out.buffers[0].src[35] == 9);
    p.play(p.capture(nullptr));
    assert(scans == 4 && p.out.draw_count == 3);
    p.cur_->bytes.clear();
    p.free_.push_back(p.cur_);
    p.cur_ = p.NewBatch();
    const auto before = p.perf_copied_bytes_;
    p.play(p.capture(nullptr));
    assert(p.perf_copied_bytes_ == before + 36);
    uint16_t wide[] = {65535, 0, 7};
    p.play(p.capture(wide));
    assert(scans == 5 && p.out.vertex_count == 3);
    const auto* ip = reinterpret_cast<const uint8_t*>(ids);
    ids[0] = 4;
    RecordedIndices wrong{ip, 2, {0, 0}};
    recorded_indices = &wrong;
    p.Draw(s, 5, 0, 3, ip);
    wrong = {ip + 2, 3, {0, 0}};
    p.Draw(s, 5, 0, 3, ip);
    recorded_indices = nullptr;
    assert(scans == 7 && p.out.base_vertex == -2);
    s.streams[0].stride = 20;
    wide[0] = 65535;
    Cmd big = p.capture(wide, false);
    assert(!p.CopyVertices(s, big));
    p.play(big);
    assert(scans == 8 && p.out.vertex_count == 3);
    auto recycle = [&] {
        p.cur_->bytes.clear();
        p.free_.push_back(p.cur_);
        p.cur_ = p.NewBatch();
    };
    s.vs_handle = 0x142;
    s.streams[0] = {32, 24};
    s.base_vertex = 5;
    for (bool indexed : {false, true}) {
        recycle();
        uint16_t ix[] = {4, 6, 5, 7};
        std::vector<Cmd> cmds;
        auto* src = ram + 1024 + (indexed ? 9 : 2) * 24;
        auto beforeBytes = p.perf_copied_bytes_;
        unsigned beforeScans = scans;
        for (int j = 0; j < 3; ++j) {
            Cmd cmd{Op::Draw};
            cmd.a = 6; cmd.b = 2; cmd.c = 4;
            if (indexed) {
                cmd.d = 1; cmd.data = p.Put(ix, sizeof(ix));
            }
            std::memset(src, 1 + (j == 2), 96);
            assert(p.CopyVertices(s, cmd));
            cmds.push_back(cmd);
        }
        assert(p.perf_copied_bytes_ - beforeBytes == 192);
        assert(p.cur_->bytes.size() == 192 + 3 * (4 + sizeof(SpanAt)) + (indexed ? 24 : 0));
        std::memset(src, 99, 96);
        ix[0] = 900;
        p.cur_->bytes.reserve(p.cur_->bytes.capacity() + 4096);
        for (int j = 0; j < 3; ++j) {
            p.play(cmds[j]);
            auto& a = p.out;
            assert(a.regs == 0x209 && a.strip && !a.decode && a.vertex_count == 4);
            assert(a.elements[0].format == DXGI_FORMAT_R32G32B32_FLOAT && !a.elements[0].offset);
            assert(a.elements[3].format == DXGI_FORMAT_B8G8R8A8_UNORM && a.elements[3].offset == 12);
            assert(a.elements[9].format == DXGI_FORMAT_R32G32_FLOAT && a.elements[9].offset == 16);
            assert(a.buffer_count == 1 && a.buffers[0].bytes == 96 && a.buffers[0].stride == 24);
            for (unsigned k = 0; k < 96; ++k)
                assert(a.buffers[0].src[k] == 1 + (j == 2));
            if (indexed) {
                uint16_t expect[] = {4, 6, 5, 7};
                assert(a.index16 && a.index_count == 4 && a.base_vertex == -4);
                assert(!std::memcmp(a.index_src, expect, sizeof(expect)));
            } else assert(!a.index_count && a.draw_count == 4);
            assert(!t_copies);
        }
        assert(scans == beforeScans + (indexed ? 3 : 0));
    }
    recycle();
    kernel::W32(36, 0);
    Cmd bad{Op::Draw};
    bad.a = 6; bad.c = 4; bad.b = sizeof(ram) / 24;
    assert(!p.CopyVertices(s, bad) && !bad.size);
    kernel::W32(36, 1024);
    uint16_t sparse[] = {2, 5000, 5};
    Cmd farDraw = p.capture(sparse, false);
    farDraw.a = 6;
    assert(p.CopyVertices(s, farDraw));
    p.play(farDraw);
    assert(p.out.draw_count == 3 && p.out.buffers[0].bytes == 72 && !p.out.index_count);
    recycle();
    s.base_vertex = 0;
    s.vs_handle = 1;
    s.vs = std::make_shared<VertexShader>();
    s.vs->inputs[0] = {0, 0, 0x32};
    s.vs->inputs[3] = {1, 0, 0x40};
    s.streams[1] = {64, 4};
    kernel::W32(68, 4096);
    s.streams[1] = {};
    Cmd shader0 = p.capture(nullptr);
    p.play(shader0);
    assert(p.out.buffer_count == 1 && p.out.regs == 1 && !t_copies);
    s.streams[1] = {64, 4};
    ram[4096] = 77;
    Cmd multi = p.capture(nullptr);
    ram[4096] = 88;
    p.play(multi);
    assert(p.out.buffer_count == 2 && p.out.buffers[1].src[0] == 77 && !t_copies);
    delete p.cur_;
}
"""
Path("build").mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(dir="build") as d:
    exe = Path(d) / "geometry.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-x", "c++", "-", "-o", str(exe)],
                   input=probe.encode("ascii"), check=True)
    subprocess.run([exe], check=True, timeout=15)
print("PASS geometry")
