"""Compare the generated HLE shader and draw entry points with original mappings."""
from pathlib import Path
import os
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
d = Path("work/runtime/xdk/d3d8.cpp").read_text("ascii")
ref = Path("refs/sdk/runtime/xdk/d3d8.cpp").read_text("utf-8-sig")


def part(src, first, end):
    i = src.index(first)
    return src[i:src.index(end, i)]


def impl(name, src, base):
    texture = Path(base, "gpu/texture.cpp").read_text("utf-8-sig")
    mapping = part(texture, "uint32_t PackColor(", "}  // namespace gpu")
    setter = "HLE_STDCALL(D3DDevice_SetPixelShaderConstant,"
    restore = part(src, "// the definition loads the combiner", setter)
    constant = part(src, setter, "// drawing")
    if name == "prior":
        restore = restore.replace("g_state.simple[method >> 2] = v;", "WriteSimple(method >> 2, v);")
        constant = constant.replace("    for (uint32_t i = 0;", """
    gpu::TouchState(g_state, &g_state.psc, sizeof(g_state.psc));
    for (uint32_t i = 0;""").replace("gpu::ApplyPixelConstants", "prior::ApplyPixelConstants")
    return "namespace " + name + " {\nusing namespace gpu;\n" + mapping + r"""
State g_state;
void SetComplex(uint32_t key, uint32_t value) { g_state.rs[key] = value; }
""" + part(d, "inline void WriteSimple(", "std::unique_ptr<gpu::Backend> g_backend;") + """
int restore() {
""" + restore + constant + "}\n"


draw_words = part(d, '// The 4928 draw entries', 'HLE_STDCALL(D3DDevice_SetStreamSource,')
cpp = r"""
#include "gpu/state.h"
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <random>

#define HLE_STDCALL(name,n) int name(std::array<uint32_t,n> a)
std::recursive_mutex g_lock;
uint8_t banks[2][2048]{};
void* HostPtr(uint32_t va) { return banks[(va >> 26) & 1] + (va & 1023); }
namespace kernel { struct Args; }
""" + draw_words + impl("prior", ref, "refs/fnr/sdk/runtime") + impl("gpu", d, "work/runtime") + r"""
unsigned g_walk = 16, cursor = 16, walks = 0, synced = 0, draws = 0;
constexpr int kDevPush = 1;
uint32_t Dev(int) { return cursor; }
void Walk(uint32_t end) { ++walks; g_walk = end; }
void SyncDeferred() { assert(cursor == g_walk); ++synced; }
auto& g_state = gpu::g_state;
struct Render {
    void Draw(const gpu::State&, uint32_t, uint32_t, uint32_t, const uint8_t*) {
        assert(synced == ++draws);
    }
} backend, *g_backend = &backend;
""" + part(d, "HLE_STDCALL(D3DDevice_DrawVertices,", "// DrawVerticesUP(") + r"""
int main() {
    auto& o = prior::g_state;
    auto& s = gpu::g_state;
    auto check = [&](const auto& old) {
        assert(o.simple == s.simple && o.rs == s.rs);
        assert(!std::memcmp(&s.psc,&o.psc,sizeof(s.psc)));
        for (size_t i=0; i<s.simple.size(); ++i)
            if (old.simple[i] != s.simple[i])
                assert(gpu::StateDirty(offsetof(gpu::State, simple)+4*i,4));
        for (size_t i=0; i<16; ++i)
            if (std::memcmp(&old.psc[i],&s.psc[i],16))
                assert(gpu::StateDirty(offsetof(gpu::State, psc)+16*i,16));
    };
    auto update = [&](unsigned reg, unsigned src, unsigned n) {
        auto old = s;
        prior::D3DDevice_SetPixelShaderConstant({reg,src,n});
        gpu::CleanState();
        gpu::D3DDevice_SetPixelShaderConstant({reg,src,n});
        check(old);
    };
    update(0,64,4);
    float minus = -0.0f;
    std::memcpy(HostPtr(64), &minus, 4);
    update(0,64,4);
    assert(std::signbit(s.psc[0][0]));
    std::mt19937 rng(2026);
    for (unsigned i=0; i<400; ++i) {
        o.ps = s.ps = std::make_shared<gpu::PixelShader>();
        for (auto& word : s.ps->def) word = rng();
        s.ps->def[57] &= ~15u;
        auto old = s;
        prior::restore();
        gpu::CleanState();
        gpu::restore();
        check(old);
        unsigned src = i%3 == 0 ? 64 : (i%3 == 1 ? 0x03ffffe0 : 0x03ffffc0);
        for (unsigned j=0; j<64; ++j) {
            float v = (rng()%512)/255.f;
            std::memcpy(HostPtr(src+4*j),&v,4);
        }
        update(i%17,src,20);
        update(0,src,4);
        auto slot = gpu::kMPsConstant0 >> 2;
        o.simple[slot] = (s.simple[slot] ^= 1);
        update(0,src,4);  // same input after inline mutation
        update(0,64,4);
        assert(!std::memcmp(s.psc.data(),HostPtr(64),64));
        update(0,64,4);
        assert(!gpu::StateDirty(0,sizeof(s)));
    }
    for (auto f : {D3DDevice_DrawVertices,D3DDevice_DrawIndexedVertices}) {
        auto before = walks;
        f({1,2,64}); assert(walks == before);
        cursor += 12;
        f({1,2,64}); assert(walks == before+1);
        cursor -= 12;
        f({1,2,64}); assert(walks == before+2);
    }
    assert(draws == 6);
    puts("PASS shader restores, rebind, inline mutation, bank splits, dirty blocks and draw order");
    for (bool changing : {false,true}) for (bool fast : {false,true}) {
        auto t = std::chrono::steady_clock::now();
        for (unsigned i=0;i<200000;++i) {
            if (changing) s.ps->def[10] = i;
            asm volatile("" ::: "memory");
            if (fast) { gpu::restore(); gpu::D3DDevice_SetPixelShaderConstant({0,64,4}); }
            else { prior::restore(); prior::D3DDevice_SetPixelShaderConstant({0,64,4}); }
        }
        auto ns = std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-t).count();
        printf("host changing=%d grouped=%d %.1f ns/restore+constants\n",changing,fast,ns/200000);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-draw11-") as tmp:
    exe = Path(tmp) / "check.exe"
    env = dict(os.environ, TEMP=tmp, TMP=tmp, TMPDIR=tmp)
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-x", "c++", "-", "-o", str(exe)],
                   input=cpp.encode("ascii"), check=True, env=env)
    subprocess.run([exe], check=True, env=env, cwd=tmp, timeout=20)
