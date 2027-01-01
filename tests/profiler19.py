"""Run the sampler with simulated libnx calls, then map samples with the real Switch ELF."""
import contextlib
import io
from pathlib import Path
import os
import re
import struct
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tools"))
import cpu_report as cr

elf = root / "build/nx/thps4.elf"
with (root / "build/nx/thps4.nro").open("rb") as f:
    header = f.read(128)
assert header[16:20] == b"NRO0"
nm = cr.bin_output("nm", "-S", "-C", "--defined-only", elf)
entry = int(re.search(r"^([0-9a-f]+) [0-9a-f]+ T sub_00116D90$", nm, re.M)[1], 16)
source = (root / "tools/profiler19.cpp").read_text("ascii")
assert source == (root / "work/switch/profiler19.cpp").read_text("ascii")
source = "\n".join(l for l in source.splitlines()
                   if not l.startswith(('#include "', '#include <switch', 'extern "C" void _start')))
stub = r"""
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <filesystem>
#include <cstdlib>
#include <fcntl.h>
#include <unistd.h>
#define LOGR(...) std::printf(__VA_ARGS__)
#define R_FAILED(rc) ((rc)!=0)
#define R_SUCCEEDED(rc) ((rc)==0)
using Result=unsigned;
using Handle=unsigned;
struct ThreadContext{struct{uint64_t x;} pc; uint64_t lr;};
struct Thread {};
enum {ThreadActivity_Runnable, ThreadActivity_Paused};
static unsigned tick, paused, reads, resumes, joins, closes, fail;
static uint8_t image[128];
namespace host{void ProfileRT(bool); bool CoreLayout(){return false;}}
namespace app{std::filesystem::path ExeDir(){return std::filesystem::current_path();}}
static unsigned current;
Handle threadGetCurHandle(){return current;}
Result threadCreate(Thread*, void(*)(void*), void*, void*, int, int, int){return fail==1;}
Result threadStart(Thread*){return fail==2;}
void threadWaitForExit(Thread*){++joins;}
void threadClose(Thread*){++closes;}
uint64_t armGetSystemTick(){return tick;}
uint64_t armGetSystemTickFreq(){return 1000;}
void svcSleepThread(uint64_t){assert(!paused);tick=tick>=290?300000:tick+1;host::ProfileRT(tick>=50&&tick<80);}
Result svcSetThreadActivity(Handle h, int op){
    assert(h==3||h==4);
    if (op==ThreadActivity_Paused){
        assert(!paused);
        if (tick==1) return 1;
        paused=h;
    } else {
        assert(h==paused);
        paused=0;
        ++resumes;
    }
    return 0;
}
Result svcGetThreadContext3(ThreadContext* ctx, Handle h){
    assert(paused==h);++reads;
    if (tick==2) return 1;
    ctx->pc.x=h==3?uintptr_t(image)+ENTRY:0;
    ctx->lr=0;
    return 0;
}
""".replace("ENTRY", str(entry))
test = r"""
int main(){
    FILE* f=fopen("header","rb");assert(f && fread(image,1,128,f)==128);fclose(f);
    for (fail=1;fail<=2;++fail){host::StartProfiler();host::StopProfiler();}
    assert(closes==1 && !joins);
    fail=0;host::StartProfiler();
    current=3;host::RegisterDrawThread(0);
    current=4;host::RegisterDrawThread(1);
    current=5;host::RegisterDrawThread(2);
    Capture(nullptr);
    host::StopProfiler(); host::StopProfiler();
    assert(closes==2 && joins==1 && !paused && reads==578 && reads==resumes);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-sample-") as tmp:
    d = Path(tmp)
    (d / "logs").mkdir()
    (d / "header").write_bytes(header)
    keep = d / "logs/cpu-00.bin"
    keep.write_bytes(b"keep")
    cpp = stub + source.replace("&_start", "image") + test
    # Windows text mode would change the raw file used by the simulated device.
    cpp = cpp.replace("O_WRONLY,", "O_WRONLY | O_BINARY,") if os.name == "nt" else cpp
    exe = d / "run.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-x", "c++", "-", "-o", exe],
                   input=cpp.encode("ascii"), check=True)
    subprocess.run([exe], cwd=d, check=True, timeout=10)
    assert keep.read_bytes() == b"keep"
    data = (d / "logs/cpu-01.bin").read_bytes()
    assert len(data) == 32 + 577 * 16
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        cr.report(data, elf, 0.01, 0.11, 3)
    assert output.getvalue().count("100 wall-time") == 2
    assert "sub_00116D90" in output.getvalue() and "[outside NRO text]" in output.getvalue()
    assert "RT presses (ms): 50" in output.getvalue()
    assert "if (!port) host::ProfileRT(p.analog[7] != 0);" in (root / "work/switch/input.cpp").read_text("ascii")
    filtered = io.StringIO()
    with contextlib.redirect_stdout(filtered):
        cr.report(data, elf, 0.01, 0.11, 3, after_rt=True)
    assert filtered.getvalue().count("60 wall-time") == 2
    before = io.StringIO()
    with contextlib.redirect_stdout(before):
        cr.report(data, elf, 0.01, 0.11, 3, before_rt=True)
    assert before.getvalue().count("40 wall-time") == 2
    wait = int(re.search(r"^([0-9a-f]+) (?:[0-9a-f]+ )?T svcWaitSynchronization$", nm, re.M)[1], 16)
    lock = int(re.search(r"^([0-9a-f]+) (?:[0-9a-f]+ )?T svcArbitrateLock$", nm, re.M)[1], 16)
    cases = [(ms, role, wait + 4, 0) for ms in (49, 50, 399, 400, 749, 750) for role in (0, 1)]
    cases.append((400, 2, 0, 0))
    cases.sort(key=lambda row: (row[0], -row[1]))
    blob = data[:32] + b"".join(cr.SAMPLE.pack(*row) for row in cases)
    for flag in ("before_rt", "after_rt"):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cr.report(blob, elf, 0, 1, 3, **{flag: True})
        assert out.getvalue().count("2 wall-time") == 2
        assert out.getvalue().count("svcWaitSynchronization") == 2
    lookup = cr.symbols(elf, cr.read_capture(data)[0])
    assert lookup(wait) == lookup(wait + 4) == "svcWaitSynchronization"
    assert lookup(lock) == "svcArbitrateLock"
    assert lookup(wait - 4) != "svcWaitSynchronization"
    for bad in (data[:32], data[:-1], b"!" + data[1:], data[:8]+bytes(20)+data[28:],
                data[:28] + struct.pack("<I", 2) + data[32:],
                data[:36] + struct.pack("<I", 2) + data[40:], data + data[32:48]):
        try:
            cr.read_capture(bad)
        except ValueError:
            continue
        raise AssertionError("bad capture accepted")
    try:
        cr.symbols(elf, "ff" * 20)
    except ValueError as e:
        assert "build ID" in str(e)
    else:
        raise AssertionError("wrong build accepted")
print("\nPASS real ELF match, bad captures, samples, offsets, resume and exit paths")
