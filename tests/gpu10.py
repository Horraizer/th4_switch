"""Check generated transform and pixel memo paths against uncached production code."""
from pathlib import Path
import os, subprocess, tempfile

os.chdir(Path(__file__).resolve().parents[1])
s = Path("work/switch/deko.cpp").read_text("ascii")
h = Path("work/switch/gfx_common.h").read_text("ascii")
r = Path("work/runtime/gpu/shaders.cpp").read_text("ascii")


def part(src, a, b):
    i = src.index(a)
    return src[i:src.index(b, i)]


assert "transform_memo_.Fill(s, size, c);" in s
cpp = r"""
#include "gpu/shaders.h"
#include <cassert>
#include <chrono>
#include <cstring>
#include <cstdio>
namespace gpu {
static int fills;
""" + part(h, "template <class Module>", "// ---- what") + part(
    h, "void MatMul(", "void LightToView(") + part(
    r, "uint64_t Hash(", "std::string VertexProgramHlsl(") + r"""
using DkShader = int;
using Sh = DrawShadersT<const DkShader*>;
struct Sink {
    int lookups = 0;
    bool ready = false;
    void EnsurePixelShader(const PixelKey&, Sh& sh) {
        ++lookups;
        sh.ph = ~sh.pkey;
        sh.ps = ready ? &lookups : nullptr;
    }
""" + part(s, "    struct PixelMemo", "    std::unordered_map<uint64_t, Tex>").replace(
    "FillTransformConstants(s, size, c);", "++fills; FillTransformConstants(s, size, c);") + r"""
    struct Stages { TexInfo info[4]{}; } stages;
    void draw(const State& s, uint64_t pgen, bool miss) {
        Sh sh;
        int prev = lookups;
""" + part(s, "    if (pgen && pixel_memo_.ps", "    if (!sh.vs || !sh.ps)") + r"""
        PixelKey ref = MakePixelKey(s, stages.info);
        assert(lookups == prev + int(miss));
        assert(sh.pkey == Hash(&ref, sizeof(ref)) && sh.ph == ~sh.pkey);
        assert(sh.ps == (ready ? &lookups : nullptr));
        assert(pixel_memo_.gen == pgen);
    }
};
}
using namespace gpu;
int main() {
    Sink b;
    State s;
    GuestExtent size{640,480};
    for (auto& m : s.transforms) for (int i : {0,5,10,15}) m[i] = 1;
    auto check = [&](bool miss) {
        int before = fills;
        DrawConstants ref, got;
        std::memset(&ref, 0x55, sizeof(ref));
        got = ref;
        FillTransformConstants(s, size, ref);
        b.transform_memo_.Fill(s, size, got);
        assert(fills == before + int(miss));
        assert(!std::memcmp(&ref, &got, sizeof(ref)));
    };
    check(true);
    s.textures[0] = 64;
    s.material[1] = 1;
    check(false);
    for (int i : {256,2,3,16,17,18,19}) {
        for (auto& x : s.transforms[i]) { x += 0.125f; check(true); check(false); }
    }
    s.transforms[256].fill(0); check(true);
    s.transforms[19][2] = 0.f; check(true);
    s.transforms[19][2] = -0.f; check(true); check(false);
    auto& v = s.viewport;
    for (auto p : {&v.x,&v.y,&v.w,&v.h,&size.w,&size.h}) { ++*p; check(true); }
    v.min_z = 0.1f; check(true);
    v.max_z = 0.9f; check(true);
    b.draw(s,1,true);
    b.ready = true;
    b.draw(s,1,true);
    b.draw(s,1,false);
    s.textures[0] += 4;
    b.draw(s,2,false);
    b.draw(s,0,false);
    b.stages.info[0].kind = kTex2D;
    b.draw(s,2,true);
    b.stages.info[0].rect = 1;
    b.draw(s,2,true);
    s.rs[kRsFogEnable] = 1;
    b.draw(s,3,true);
    s.tss[0][kTssAlphaKill] = 4;
    b.draw(s,4,true);
    s.simple[kMAlphaTestEnable >> 2] = 1;
    s.simple[kMAlphaFunc >> 2] = 0x201;
    b.draw(s,0,true);
    s.ps = std::make_shared<PixelShader>();
    b.draw(s,5,true);
    s.ps->def[56] ^= 1;
    b.draw(s,6,true);
    b.draw(s,7,false);
    puts("PASS transform bytes, key changes, generation fallback, deferred shader");
    s.transforms[256] = s.transforms[2];
    DrawConstants c{};
    for (bool cached : {false,true}) {
        auto t = std::chrono::steady_clock::now();
        for (int i = 0; i < 200000; ++i) {
            asm volatile("" ::: "memory");
            if (cached) b.transform_memo_.Fill(s, size, c);
            else FillTransformConstants(s, size, c);
            asm volatile("" : : "m"(c) : "memory");
        }
        double ns = std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-t).count();
        printf("host repeated transform cached=%d %.1f ns/call\n", int(cached), ns/200000);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-gpu10-") as tmp:
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    exe = Path(tmp) / "test.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-x", "c++", "-", "-o", str(exe)],
                   input=cpp.encode("ascii"), env=env, check=True)
    subprocess.run([exe], cwd=tmp, env=env, check=True, timeout=15)
