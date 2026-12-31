"""Exercise the generated allocation paths with deterministic local failures."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
os.chdir(root)
os.environ["PATH"] = "C:/Strawberry/c/bin;" + os.environ["PATH"]


def part(path, begin, end):
    d = (Path("work") / path).read_text("ascii")
    a = d.index(begin)
    return d[a:d.index(end, a)]


mem = Path("work/runtime/kernel/memory.cpp").read_text("ascii")
mem = mem.replace('#include "core/log.h"', """#define LOGR(...)
#define LOGE(...)
#define LOGI(...)
static bool deny;
""")
mem = mem.replace("bool Commit(uint32_t va, uint32_t size) {",
                  "bool Commit(uint32_t va, uint32_t size) { if (deny && !InPhysical(va)) return false;")
spawn = part("runtime/kernel/threads.cpp", "bool Spawn(", "\n}  // namespace")
spawn = spawn.replace("::CreateThread(", "FailThread(")
audio = part("runtime/xdk/dsound.cpp", "BUFFER(SetBufferData, 3)", "\nBUFFER(Play, 4)")
guard = part("src/hooks.cpp", "void ListInsertGuard(", "\nvoid ArgWalkGuard(")
deko = "switch/deko.cpp"
targets = part(deko, "Target* DekoBackend::FindTarget(", "Target* DekoBackend::EnsureTarget(")
check = part(deko, "Target* DekoBackend::EnsureTarget(", "    Target t;")
code = mem + r"""
#include <cassert>
#include <cstdio>
#include <functional>
#include <memory>
#include <unordered_map>

template<class... A> HANDLE FailThread(A...) { return nullptr; }
""" + spawn + r"""
struct Voice {
    unsigned data, owned, bytes, play_len, loop_len, play_start, loop_start;
    int pos, block;
};
#define BUFFER(name,n) unsigned name(Voice& v, const unsigned* a)
""" + audio + r"""
struct X86Context { unsigned esp, ecx; };
namespace kernel {
unsigned R32(unsigned va) {
    unsigned v;
    std::memcpy(&v, mem::Base() + va, sizeof(v));
    return v;
}
template<typename T> T& G(unsigned va) { return *reinterpret_cast<T*>(mem::Base() + va); }
}
""" + guard + r"""
struct Target { unsigned data, gw, gh, gfmt; bool depth; int img, fb; };
struct Surface { unsigned header, data, gw, gh, format; };
struct TargetMemo { Surface s; Target* t; };
using DkMemBlock = int;
struct Late { unsigned long long work[2]; int rb[2], down; };
bool waited = false;
struct {
    void DestroyBlock(int b) { assert(waited && b == 14); released++; }
    int released;
} device_;
struct DekoBackend {
    std::unordered_map<uint64_t, Target> targets_;
    std::unordered_map<uint32_t, Late> late_;
    std::mutex late_lock_;
    Target *draw_rt_ = nullptr, *draw_ds_ = nullptr;
    TargetMemo target_memo_[2]{};
    uint64_t completed_ = 3;
    void Submit(bool wait) { assert(wait); waited = true; }
    void Retire(int&) {}
    unsigned TargetMapKey(unsigned d, bool) { return d; }
    void SurfaceSize(const Surface& s, unsigned& w, unsigned& h) { w=s.gw; h=s.gh; }
    Target* FindTarget(const Surface&, bool);
    Target* EnsureTarget(const Surface&, bool);
    void ReleaseTarget(std::unordered_map<uint64_t, Target>::iterator);
};
""" + targets + check + r"""
    return nullptr; // new allocation is a cache miss
}
int main() {
    using namespace mem;
    assert(Init());
    deny = true;
    assert(!ReserveImage(0x10000, 0x14000));
    assert(!IsCommitted(0x10000));
    deny = false;
    assert(ReserveImage(0x10000, 0x14000));
    assert(!ReserveImage(0x10000, 0x14000));
    auto initial = Query().virtual_committed;
    unsigned base = 0, size = 8 * kPage;
    const unsigned flags = kMemReserve | kMemCommit;
    deny = true;
    assert(AllocateVirtual(base, size, flags, 4) == 0xc0000017);
    assert(base == 0 && size == 8 * kPage && Query().virtual_committed == initial);
    assert(!AllocStack(kPage) && !AllocSystem(1024));
    deny = false;
    assert(AllocateVirtual(base, size, kMemReserve, 4) == 0 && base == 0x30000);
    unsigned chunk = kPage;
    assert(AllocateVirtual(base, chunk, kMemCommit, 4) == 0);
    auto next = base + kPage;
    deny = true;
    assert(AllocateVirtual(next, chunk, kMemCommit, 4) == 0xc0000017);
    assert(!IsCommitted(next) && IsCommitted(base) && Query().virtual_committed == initial + 1);
    deny = false;
    unsigned excess = 2 * size;
    assert(FreeVirtual(base, excess, kMemDecommit) != 0 && IsCommitted(base));
    assert(FreeVirtual(base, size, kMemRelease) == 0);
    assert(!AllocStack(~0u) && !AllocSystem(~0u) && !AllocContiguous(~0u,0,~0u,4));
    auto top = AllocStack(kPage);
    assert(top == kStackBase + 0x20000 && IsCommitted(top - 4));
    FreeStack(top);
    assert(!IsCommitted(top - 4));
    unsigned cell = AllocSystem(1024);
    assert(cell == kSystemBase);
    Voice v{};
    v.data = v.owned = AllocContiguous(kPage,0,~0u,4);
    assert(v.data);
    auto old = v.data;
    unsigned args[3] = {0, 0, kPhysicalSize};
    assert(SetBufferData(v,args) == 0x8007000e && v.data == old && v.owned == old);
    assert(AllocationSize(old) == kPage);
    args[2] = 2*kPage;
    assert(!SetBufferData(v,args) && v.data && v.data != old && !AllocationSize(old));
    FreeContiguous(v.owned);
    // A full pool can still resize its only replaceable object.
    constexpr unsigned mib = 1u << 20;
    v = {};
    v.data = v.owned = AllocContiguous(mib,0,~0u,4);
    unsigned filler = AllocContiguous(62*mib,0,~0u,4);
    assert(filler && v.owned);
    old = v.data;
    mem::Base()[old] = 42;
    v.pos = 5;
    args[2] = mib;
    assert(!SetBufferData(v,args) && v.owned == old && !mem::Base()[old] && !v.pos);
    mem::Base()[old] = 17;
    args[2] = 2*mib;
    assert(SetBufferData(v,args) == 0x8007000e && v.data == old && v.bytes == mib);
    assert(AllocationSize(old) == mib && mem::Base()[old] == 17);
    args[2] = kPage;
    assert(!SetBufferData(v,args) && AllocationSize(v.owned) == kPage);
    args[2] = mib;
    assert(!SetBufferData(v,args) && AllocationSize(v.owned) == mib);
    FreeContiguous(v.owned);
    FreeContiguous(filler);
    auto ref = std::make_shared<unsigned>(1);
    assert(!Spawn([ref] { assert(false); }) && ref.use_count() == 1);
    unsigned list = cell + 32, node = cell + 64;
    X86Context ctx{cell, list};
    kernel::G<unsigned>(cell+4) = node;
    ListInsertGuard(ctx,nullptr);
    assert(ctx.ecx == list);
    kernel::G<unsigned>(list+4) = 0x800;
    ListInsertGuard(ctx,nullptr);
    assert(!ctx.ecx && kernel::R32(list+4) == 0x800);
    kernel::G<unsigned>(list+4) = 0;
    kernel::G<unsigned>(cell+4) = 0;
    ctx.ecx = list;
    ListInsertGuard(ctx,nullptr);
    assert(!ctx.ecx && !kernel::R32(cell+4));
    FreeSystem(cell);
    DekoBackend g;
    Surface s{1,0x80300000,640,480,4};
    auto& target = g.targets_[s.data];
    target = Target{s.data,640,480,4,false};
    g.draw_rt_ = &target;
    g.late_[s.data] = Late{{2,4},{0,14},0};
    assert(g.FindTarget(s,false) && g.EnsureTarget(s,false) == &target);
    assert(!waited);
    s.format = 2;
    assert(!g.FindTarget(s,false) && !g.EnsureTarget(s,false));
    assert(!g.draw_rt_ && !g.target_memo_[0].t && g.targets_.empty() && g.late_.empty());
    assert(waited && device_.released == 1);
    std::puts("guest allocation, stack, thread, audio, list and surface checks passed");
}
"""
Path("build/smoke").mkdir(exist_ok=True, parents=True)
with tempfile.TemporaryDirectory(dir="build/smoke", prefix="alloc-") as name:
    cpp = Path(name) / "checks.cpp"
    exe = cpp.with_suffix(".exe")
    cpp.write_text(code, "ascii")
    subprocess.run(["g++", "-std=c++20", "-DNOMINMAX", "-Iwork/runtime", cpp, "-o", exe], check=True)
    subprocess.run([exe], check=True, timeout=30)
