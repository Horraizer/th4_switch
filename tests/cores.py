"""Run the actual placement policy with emulated libnx calls."""
from pathlib import Path
import os
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
source = Path("work/switch/cores.cpp").read_text("ascii")
stub = r"""
#include <cassert>
#include <cstdio>
#include <cstdint>
#include <atomic>
using u64 = uint64_t;
using u32 = uint32_t;
using s32 = int32_t;
using Result = unsigned;
constexpr int CUR_THREAD_HANDLE = -1, CUR_PROCESS_HANDLE = -2;
constexpr int InfoType_CoreMask = 0;
#define R_FAILED(rc) ((rc) != 0)
#define R_SUCCEEDED(rc) ((rc) == 0)
#define LOGR(...) std::printf(__VA_ARGS__)
namespace host { bool enabled = true; bool CoreLayout() {return enabled;} }
static int offered[2];
namespace host { void RegisterDrawThread(int r) { assert(r==0||r==1); ++offered[r]; } }
static u64 allowed = 7, actual;
static s32 core;
static int calls, reads;
static Result fail = 0, deny = 0;
Result svcGetInfo(u64* out, int type, int who, u64 id) {
    assert(type == InfoType_CoreMask && who == CUR_PROCESS_HANDLE && !id);
    *out = allowed;
    return fail;
}
Result svcSetThreadCoreMask(int who, s32 preferred, u64 mask) {
    assert(who == CUR_THREAD_HANDLE && mask == (1ULL << preferred));
    assert((mask & allowed) == mask);
    ++calls;
    if (!deny) {core = preferred; actual = mask;}
    return deny;
}
Result svcGetThreadCoreMask(s32* id, u64* mask, int who) {
    assert(who == CUR_THREAD_HANDLE);
    ++reads;
    *id = core; *mask = actual;
    return 0;
}
"""
test = r"""
int main() {
    fnr3_place_thread(-1);
    fnr3_place_thread(3);
    host::enabled = false;
    for (int i = 0; i < 3; ++i) fnr3_place_thread(i);
    assert(reads==3 && !calls && offered[0]==1 && offered[1]==1);
    host::enabled = true;
    fnr3_place_thread(0);
    assert(actual == 2);
    fnr3_place_thread(1);
    assert(actual == 4 && offered[0]==2 && offered[1]==2);
    fnr3_place_thread(2);
    assert(actual == 1 && calls == 3);
    allowed = 3;
    fnr3_place_thread(1);
    allowed = 7;
    fail = 1;
    fnr3_place_thread(2);
    assert(calls == 3);
    fail = 0;
    deny = 1;
    fnr3_place_thread(1);
    assert(calls == 4 && actual == 1);
    deny = 0;
    fnr3_place_thread(1);
    assert(calls == 5 && actual == 4);
    puts("PASS core masks, disabled, unavailable, refused, retry");
}
"""
with tempfile.TemporaryDirectory(prefix="th4-cpu-") as folder:
    exe = Path(folder) / "cores.exe"
    program = stub + "\n".join(l for l in source.splitlines() if not l.startswith("#include")) + test
    subprocess.run(["g++", "-std=c++20", "-x", "c++", "-", "-o", exe],
                   input=program.encode("ascii"), check=True)
    subprocess.run([exe], check=True, timeout=10)
guest = Path("work/runtime/kernel/threads.cpp").read_text("ascii")
assert "constexpr int kGuestCore = 1;" in guest and "NameHostThread(name, true);" in guest
assert "if (!guest && fnr3_place_thread)" in guest
assert "bool g_core_layout = true;" in Path("work/switch/main.cpp").read_text("ascii")
assert "core_layout = true" in Path("thps4-settings.toml").read_text("ascii")
