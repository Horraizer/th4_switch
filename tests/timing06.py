"""Exercise the same sampling and budget arithmetic used in production."""
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
deko = Path("work/switch/deko.cpp").read_text("ascii")
q = Path("work/runtime/gpu/render_thread.cpp").read_text("ascii")
assert 'render_sampler_.Next(gpu::g_gpu_draw_times)' in deko
assert 'if (gpu::g_gpu_draw_times && timed_draws_slot_ < 0' in deko
assert 't = profile ? TickNs() : 0' in deko
assert 'if (!profile) return;' in deko
assert q.index('title_window_.Frame(StampNs(title_start_), perf_draws_, perf_capture_ns_)') < q.index('FlushPerf();') < q.index('Wait(last_present_') < q.index('title_start_ = StampNow()')
assert q.index('const uint64_t state_ns = sample ?') < q.index('CaptureGeometry(s, c, indices, copy)') < q.index('title_window_.Sample(')
# Stage exactly the diagnostics emitted by the prepared runtime.
verify_metrics = runpy.run_path("tools/stage.py")["verify_metrics"]
prepared = (deko + q).encode("ascii")
verify_metrics(prepared)
for marker in (b"perf: sampled CPU phases", b"cpu: screen acquire",
               b"cpu: title between frame waits", b"cpu: full signatures reused"):
    try:
        verify_metrics(prepared.replace(marker, b"perf: phase timing off"))
    except SystemExit as e:
        assert str(e) == "FAIL missing runtime marker " + marker.decode("ascii")
    else:
        raise AssertionError(marker)
print("PASS staging markers and stale runtime rejection")
src = r"""
#include "gpu/cpu06.h"
#include <cassert>
#include <cstdio>
int main() {
    thps::DrawSampler s;
    assert(!s.Take());
    unsigned groups[16]{};
    for (unsigned i=0; i<128000; ++i) {
        if (s.Next()) ++groups[i%16];
    }
    for (auto n:groups) assert(n>=58 && n<=68);
    auto n=s.Take();
    assert(n>=998 && n<=1002 && !s.Take());
    s.serial=0xffffffe0u;
    for (int i=0;i<90;i++) assert(s.Next(true));
    assert(s.Take()==90 && s.serial==58);
    thps::TitleWindow w;
    w.Sample(250,280);
    w.Sample(155,154);
    w.Frame(16666666, 21, 3000000);
    assert(!w.late && !w.late_draws && !w.late_capture && !w.late_total);
    w.Frame(16666667, 78, 5400000);
    assert(w.draws==99 && w.capture==8400000 && w.late_draws==78);
    assert(w.late_capture==5400000 && w.late_total==16666667);
    assert(w.frames==2 && w.late==1 && w.total==33333333 && w.peak==16666667);
    assert(w.state==405 && w.geometry==30);
    w={};
    assert(!w.draws && !w.capture && !w.late_total && !w.late_draws && !w.late_capture);
    assert(!w.total && !w.peak && !w.late && !w.geometry && !w.frames && !w.state);
    std::puts("PASS draw sampling, wrap, full mode, budget, window resets");
}
"""
with tempfile.TemporaryDirectory(prefix="th4-timing-") as tmp:
    exe = Path(tmp) / "time.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-x", "c++", "-", "-o", exe],
                   input=src.encode("ascii"), check=True)
    subprocess.run([exe], check=True, timeout=15)
