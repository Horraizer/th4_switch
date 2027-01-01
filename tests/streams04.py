"""Run actual stream state writes against a full group sender and simulated header ring."""
from pathlib import Path
import os
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
q = Path("work/runtime/gpu/render_thread.cpp").read_text("ascii")


def part(start, end):
    i = q.index(start)
    return q[i:q.index(end, i)]


source = r"""
#include "gpu/state.h"
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <smmintrin.h>
namespace kernel {
uint32_t guest[16384];
void* HostPtr(uint32_t addr) { return guest+addr/4; }
uint32_t R32(uint32_t addr) { return guest[addr/4]; }
}
using namespace gpu;
constexpr uint32_t kHeaderBytes = 20, kHeaderCount = 26, kHeaderRecord = 0x80000000u;
""" + part("size_t At(const State&", "\nstd::vector<Range> StateRanges") + \
    part("bool Same(const uint8_t*", "\n}\n") + r"""
}
struct Probe {
    State sent_{}, actual{};
    bool ring_ = true, track = false;
    struct Batch { std::vector<uint8_t> bytes; } batch, *cur_ = &batch;
    uint8_t records[16][24]{};
#define __SWITCH__
""" + part("    void Snapshot(", "    // a snapshot in the batch") + \
    part("    bool compact_streams_", "    // the render thread: the copy") + \
    part("    void Delta(", "    // what changed since") + r"""
#undef __SWITCH__
    void send(const State& s, bool reuse, bool old) {
        batch.bytes.clear();
        if (old) {
            Delta(&sent_.streams, &s.streams, sizeof(s.streams));
            bool keep = reuse && batch.bytes.empty();
            for (unsigned i = 0; i < 16; ++i) HeaderAt(&sent_.streams[i].vb, s.streams[i].vb, 8+i, keep);
            return;
        }
        const bool read_streams = true;
""" + part("        if (read_streams) {", "        if (read_targets && reuse && ring_ && SameTargets24(s)) {") + r"""
    }
    void apply(const State& s) {
        uint8_t* a = reinterpret_cast<uint8_t*>(&actual);
        size_t off = At(actual, &actual.streams);
        for (size_t i = 0; i < batch.bytes.size();) {
            auto* data = batch.bytes.data()+i;
            uint32_t head[2];
            std::memcpy(head, data, 8);
            size_t at = head[0] & ~kHeaderRecord;
            assert(at >= off && at < off + sizeof(s.streams));
            if (head[0] & kHeaderRecord) {
                assert(head[1] == 24 && !((at-off)%8));
                size_t j = (at-off)/8;
                std::memcpy(records[j], data+8, 24);
                actual.streams[j].vb = 0x80000000u + uint32_t(j);
            } else {
                assert(at+head[1] <= off+sizeof(s.streams));
                std::memcpy(a+at, data+8, head[1]);
            }
            i += 8+head[1];
            assert(i <= batch.bytes.size());
        }
        assert(!std::memcmp(&sent_.streams, &s.streams, sizeof(s.streams)));
        for (int i=0; i<16; ++i) {
            assert(actual.streams[i].stride == s.streams[i].stride);
            if (s.streams[i].vb && ring_) {
                assert(actual.streams[i].vb == 0x80000000u+i);
                uint8_t expected[24];
                Snapshot(s.streams[i].vb, expected);
                assert(!std::memcmp(records[i], expected, 24));
            } else assert(actual.streams[i].vb == s.streams[i].vb);
        }
    }
};
int main() {
    for (auto ring : {false,true}) {
        State s;
        Probe fast, full;
        fast.ring_ = full.ring_ = ring;
        for (unsigned i=0; i<20000; ++i) {
            auto h = 64 + (i%59)*64;
            kernel::guest[h/4+1] = i;
            s.streams[0] = {i%37 ? h : 0U, (i%9 == 0) ? 32U : 24U};
            for (int j=1; j<16; ++j)
                s.streams[j] = (i%71 == unsigned(j)) ? State::Stream{h+64,16} : State::Stream{};
            if (i%43==0) s.streams[15].stride = 12;
            fast.track = i%53 == 0;
            bool reuse = (i%17 != 0) && !fast.track;
            fast.send(s,reuse,false);
            full.send(s,reuse,true);
            fast.apply(s);
            full.apply(s);
            kernel::guest[h/4+1] ^= 512;
            fast.send(s,true,false);
            fast.apply(s);
            fast.send(s,false,false);
            fast.apply(s);
        }
    }
    for (int r=0; r<6; ++r) {
        bool old = (r%2)==0;
        State s;
        Probe q;
        size_t bytes = 0;
        auto start = std::chrono::steady_clock::now();
        for (unsigned i=0; i<250000; ++i) {
            s.streams[0] = {64+(i%61)*64,24};
            q.send(s,i%128!=0,old);
            bytes += q.batch.bytes.size();
        }
        double ns = std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-start).count();
        std::printf("%s %zu bytes, %.1f ns/visit\n", old ? "full" : "compact", bytes, ns/250000);
        std::fflush(stdout);
        assert(old ? bytes==42000000 : bytes<9000000);
    }
    std::puts("PASS stream snapshots, header mutation, stride, extra streams and refresh");
}
"""
with tempfile.TemporaryDirectory(prefix="th4-streams-") as tmp:
    exe = Path(tmp) / "streams.exe"
    subprocess.run(["g++", "-std=c++20", "-msse4.1", "-O2", "-Iwork/runtime", "-x", "c++", "-", "-o", str(exe)],
                   input=source.encode("ascii"), check=True)
    subprocess.run([exe], check=True, timeout=15)
