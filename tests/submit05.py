"""Differential test for the real queue's TrackDraw and LastUse."""
from pathlib import Path
import os
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
q = Path("work/runtime/gpu/render_thread.cpp").read_text("ascii")


def part(a, b):
    i = q.index(a)
    return q[i:q.index(b, i)]


track = part("    void TrackDraw(", "    // Only the command still")
assert "used_.fill(0)" in track
track = track.replace("void TrackDraw(", "[[gnu::noinline]] void TrackDraw(")
src = r"""
#include "gpu/state.h"
#include <cassert>
#include <cstdio>
#include <chrono>
#include <unordered_map>
#include <unordered_set>
#include <algorithm>
using namespace gpu;
namespace mem { uint32_t VirtualFromPhysical(uint32_t v) { return v; } }
constexpr size_t kBatchCommands = 256;
struct Probe {
    struct Batch { uint64_t id = 1; std::vector<int> cmds; } b, *cur_ = &b;
    bool compact_streams_ = false, g_track_state = false;
    unsigned submits = 0;
    void Submit() { ++submits; ++b.id; b.cmds.clear(); }
""" + part("    static size_t RecentSlot(", "    // BREXTREME: the values") + \
    part("    struct UseSlot {", "    // the title thread's per-draw") + \
    part("    std::array<uint32_t, 26> used_", "    std::unordered_set<uint64_t> logged_") + \
    part("    void Use(uint32_t header)", "    uint64_t Submit()") + track + r"""
    [[gnu::noinline]] void old(const State& s) {
        std::array<uint32_t, 26> used;
        for (size_t i = 0; i < 4; i++) used[i] = s.textures[i], used[4+i] = s.palettes[i];
        for (size_t i = 0; i < 16; i++) used[8+i] = s.streams[i].vb;
        used[24] = s.rt.header; used[25] = s.zs.header;
        if (cur_->id != used_batch_ || used != used_) {
            for (auto h : used) Use(h);
            used_ = used;
            used_batch_ = cur_->id;
        }
        Written(s.rt);
        if (cur_->cmds.size() >= kBatchCommands) Submit();
    }
};
int main() {
    Probe a, b;
    State s;
    uint32_t h[64]{};
    for (unsigned i=1; i<63; ++i) h[i]=64*i;
    h[63]=4096;
    while (a.RecentSlot(h[63]) != a.RecentSlot(h[1])) h[63] += 4;
    s.textures[0] = h[1];
    auto check = [&] {
        a.b.cmds.push_back(1); b.b.cmds.push_back(1);
        a.TrackDraw(s); b.old(s);
        for (auto v : h) assert(a.LastUse(v) == b.LastUse(v));
        assert(a.b.id == b.b.id && a.submits == b.submits);
        assert(a.written_ == b.written_ && a.last_written_ == b.last_written_);
    };
    s.streams[15].vb = h[50];
    check();
    a.compact_streams_ = true;
    s.streams[15] = {};
    check();
    a.Use(h[63]); b.Use(h[63]);
    assert(a.LastUse(h[1]) == 1);
    check();
    a.Submit(); b.Submit();
    check();
    assert(a.LastUse(h[50]) == 1 && a.LastUse(h[1]) == 2);
    a.g_track_state = true;
    s.streams[15].vb = h[50];
    check();
    assert(a.LastUse(h[50]) == 2);
    for (unsigned i=0; i<30000; ++i) {
        s.textures[1] = h[(i/7)%64];
        s.palettes[(i/17)%4] = h[(i/29)%64];
        s.streams[0].vb = h[i%64];
        s.rt.header = h[(i/41)%64]; s.rt.data = 1+i%8;
        s.zs.header = h[(i/53)%64];
        a.g_track_state = i%23==0;
        a.compact_streams_ = i%5!=0;
        s.streams[1+i%15].vb = h[62];
        if (a.compact_streams_ && !a.g_track_state)
            for (int j=1; j<16; ++j) s.streams[j] = {};
        if (i%11==0) { a.Use(h[63]); b.Use(h[63]); }
        if (i%1001==0) { a.Submit(); b.Submit(); }
        check();
    }
    std::puts("PASS 30000 draws, collisions, extra streams, batches, targets");
    for (int mode=0; mode<4; ++mode) {
        double times[2][7];
        for (int r=0; r<7; ++r) for (int j=0; j<2; ++j) {
            int fast = (r+j)&1;
            Probe p;
            p.compact_streams_ = mode != 3;
            State t;
            if (mode==3) t.streams[15].vb = h[5];
            t.rt.header = h[1]; t.rt.data = 8; t.zs.header = h[2];
            t.textures[0] = h[3]; t.textures[1] = h[4];
            constexpr int n = 400000;
            auto start = std::chrono::steady_clock::now();
            for (int i=0; i<n; ++i) {
                if (mode==2) t.textures[0] = h[5+i%24];
                t.streams[0].vb = h[30+(mode ? i%31 : 0)];
                if (!(i%128)) p.Submit();
                if (fast) p.TrackDraw(t); else p.old(t);
            }
            auto elapsed = std::chrono::steady_clock::now()-start;
            assert(p.LastUse(t.streams[0].vb)==p.b.id && p.LastUse(h[1])==p.b.id);
            times[fast][r] = std::chrono::duration<double,std::nano>(elapsed).count()/n;
        }
        for (auto& row : times) std::sort(row,row+7);
        std::printf("mode %d old %.1f new %.1f ns/draw\n",mode,times[0][3],times[1][3]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-submit05-") as tmp:
    exe = Path(tmp) / "submit.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-x", "c++", "-", "-o", str(exe)],
                   input=src.encode("ascii"), check=True)
    subprocess.run([exe], check=True, timeout=20)
