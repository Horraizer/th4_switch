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
struct Batch { uint64_t id; std::vector<uint8_t> bytes; };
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
