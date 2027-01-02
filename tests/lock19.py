"""Exercise the prepared device lock, both with test TLS and with the host alias."""
from pathlib import Path
import os, subprocess, sys, tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import lock19
import bind26

base = Path("work/runtime")
assert (base / "xdk/lock19.h").read_bytes() == Path("tools/lock19.h").read_bytes()
for path, changes in lock19.FILES.items():
    s = (base / path).read_text("ascii")
    if path == bind26.PATH:
        # Both alternatives take the original guard at the stream bind.
        # Check each compiled selection before testing the pre-bind overlay.
        assert s.count(bind26.OPEN) == s.count(bind26.END) == 1
        left, rest = s.split(bind26.OPEN)
        branches, right = rest.split(bind26.END)
        first, second = branches.split("#else\n")
        for branch in (first, second):
            assert branch.count("std::lock_guard lock(g_lock);") == 1
            selected = left + branch + right
            assert lock19.runtime(path, selected, str.replace) == selected
        s = bind26.runtime(path, s, str.replace, reverse=True)
        assert s == left + first + right
    raw = s
    for old, new, count in changes:
        assert raw.count(new) == count
        raw = raw.replace(new, old)
    assert lock19.runtime(path, raw, str.replace) == lock19.runtime(path, s, str.replace) == s
    for bad in (raw.replace(old, "", 1), raw + old):
        try:
            lock19.runtime(path, bad, str.replace)
        except ValueError:
            pass
        else:
            raise AssertionError("Accepted changed lock sites")
assert lock19.runtime("gpu/render_thread.cpp", s, str.replace) == s
assert s.count("lock(g_lock)") == 48 and "std::recursive_mutex" not in s
decl = next(line for line in s.splitlines() if line.endswith(" g_lock;"))
getter = next(line for line in s.splitlines() if "Lock() { return g_lock;" in line)
guard = next(line for line in s.splitlines() if "lock(g_lock);" in line)
cpp = r"""
#include "xdk/d3d8.h"
#include <algorithm>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <thread>
#include <type_traits>
#include <vector>
namespace d3d {
namespace {
""" + decl + "\n}\n" + getter + r"""
}
using namespace d3d;
using M = DeviceLock19;
static_assert(std::is_same_v<decltype(d3d::Lock()), M&>);
#if defined(THPS_TEST_LOCK19) && !defined(THPS_REFERENCE_LOCK19)
#define ACTIVE19
static_assert(!std::is_same_v<M,std::recursive_mutex>);
#else
static_assert(std::is_same_v<M,std::recursive_mutex>);
#endif
static unsigned value=0;
static void nested(int n){
""" + guard + r"""
    if(n) nested(n-1);
    else ++value;
}
int main(){
    auto& m=d3d::Lock();
    assert(&m==&g_lock);
    constexpr unsigned N=5, loops=4000;
    std::atomic<unsigned> attempted{}, entered{};
    std::vector<std::thread> pool;
    m.lock(); m.lock(); assert(m.try_lock());
    for(unsigned i=0;i<N;++i) pool.emplace_back([&]{
        assert(!m.try_lock());
        ++attempted;
        std::lock_guard outer(m);
        assert(m.try_lock());
        m.unlock();
        assert(value==900+entered.load());
        ++value;
        ++entered;
    });
    while(attempted!=N) std::this_thread::yield();
#ifdef ACTIVE19
    while(m.waiters19()!=N) std::this_thread::yield();
#endif
    m.unlock(); m.unlock();
    assert(!entered);
    nested(15);
    assert(value==1);
    value=900;
    m.unlock();
    for(auto& t:pool) t.join();
    assert(entered==N && value==900+N);
    pool.clear();
    std::atomic<int> inside{};
    std::atomic<bool> run{};
    value=0;
    for(unsigned i=0;i<N;++i) pool.emplace_back([&]{
        while(!run.load()) std::this_thread::yield();
        for(unsigned j=0;j<loops;++j){
            std::lock_guard outer(m);
            assert(inside.fetch_add(1)==0);
            unsigned prior=value;
            if(!(j%97)) std::this_thread::yield();
            nested(j%4);
            assert(value==prior+1);
            assert(inside.fetch_sub(1)==1);
        }
    });
    run=true;
    for(auto& t:pool) t.join();
    assert(value==N*loops && m.try_lock());
    m.unlock();
#ifdef ACTIVE19
    assert(!m.waiters19());
#endif
    double ns[7];
    constexpr unsigned reps=250000;
    for(auto& sample:ns){
        auto start=std::chrono::steady_clock::now();
        for(unsigned i=0;i<reps;++i) nested(0);
        sample=std::chrono::duration<double,std::nano>(
            std::chrono::steady_clock::now()-start).count()/reps;
    }
    assert(value==N*loops+7*reps);
    std::sort(ns,ns+7);
    std::printf("PASS recursive, blocked handoff, visibility, %u contended, %.2f ns/uncontended\n",
                N*loops,ns[3]);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-lock19-") as tmp:
    exe = Path(tmp) / "check.exe"
    env = dict(os.environ, TEMP=tmp, TMP=tmp, TMPDIR=tmp)
    for flags in ([], ["-DTHPS_TEST_LOCK19"], ["-DTHPS_TEST_LOCK19", "-DTHPS_REFERENCE_LOCK19"]):
        print(flags or "host", flush=True)
        subprocess.run(["g++", "-std=c++20", "-O2", "-pthread", "-Iwork/runtime", *flags,
                        "-x", "c++", "-", "-o", str(exe)], input=cpp.encode("ascii"),
                       env=env, check=True)
        subprocess.run([exe], cwd=tmp, env=env, check=True, timeout=40)
