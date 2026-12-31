"""Exercise the generated pipeline and resource decisions without a GPU."""
from pathlib import Path
import os
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
s = Path("work/switch/deko.cpp").read_text("ascii")


def part(start, end):
    i = s.index(start)
    return s[i:s.index(end, i)]


cpp = r"""
#include "gpu/vertex.h"
#include "render_cache.h"
#include <cstdio>
using namespace gpu;
using DkGpuAddr = uint64_t;
using DkResHandle = uint32_t;
using DkShader = int;
enum DkStage { DkStage_Vertex, DkStage_Fragment };
constexpr int kUboRange = 3072, DkStageFlag_GraphicsMask = 3;
struct Test {
""" + part("    thps::DrawBindings<Assembled> bindings_;", "    uint64_t pipeline_hits_") + r"""
    State s;
    Assembled a;
    int shaders[3]{};
    struct { const int *vs, *ps; } sh{shaders, shaders + 1};
    struct Upload { DkGpuAddr gpu; } vc{1}, dc{2};
    std::array<DkResHandle, 4> tex{};
    int binds = 0, textures = 0, uniforms = 0;
    void dkCmdBufBindShaders(int, int, const int**, int) { ++binds; }
    void dkCmdBufBindUniformBuffer(int, DkStage, int, DkGpuAddr, int) { ++uniforms; }
    void dkCmdBufBindTextures(int, DkStage, int, const uint32_t*, int) { ++textures; }
    bool draw(uint64_t pgen) {
        int cmd = 0;
""" + part("    const bool reuse = bindings_.Reuse(", "    phase(kPhPipeline)") + r"""
        dynamic_.valid = true;
        return reuse;
    }
};
#define CHECK(x) do { if (!(x)) { std::printf("FAIL %d: %s\n", __LINE__, #x); return 1; } } while (0)
int main() {
    Test t;
    t.a.buffer_count = 1;
    thps::DrawBindings<Assembled> old;
    int baseline = 0;
    uint64_t gen = 0;
    for (int i = 0; i < 1024; ++i) {
        t.s.textures[0] = t.tex[0] = 1 + (i & 1);
        t.s.psc[0][0] = float(i);
        ++t.dc.gpu;
        ++gen;
        baseline += !old.Reuse(gen, t.sh.vs, t.sh.ps, t.a);
        CHECK(t.draw(gen) == (i != 0));
    }
    CHECK(baseline == 1024 && t.binds == 1);
    CHECK(t.textures == 1024 && t.uniforms == 2050);
    std::printf("pipeline binds %d -> %d, textures %d, uniforms %d\n",
                baseline, t.binds, t.textures, t.uniforms);
    for (auto method : {kMBlendEnable,kMSrcBlend,kMDestBlend,kMBlendColor,kMBlendOp,
                        kMColorWriteEnable,kMZWriteEnable,kMZFunc,kMStencilWriteMask,
                        kMStencilFunc,kMStencilRef,kMStencilMask,kMStencilZFail,kMStencilPass,
                        kMSolidOffsetEnable,kMSlopeScale,kMDepthOffset,kMDepthClipControl}) {
        t.s.simple[method >> 2] ^= 1;
        CHECK(!t.draw(++gen));
        CHECK(t.draw(gen));
    }
    for (auto r : {kRsZEnable,kRsStencilEnable,kRsStencilFail,kRsCullMode,kRsFillMode}) {
        t.s.rs[r] ^= 1;
        CHECK(!t.draw(++gen));
    }
    t.s.zscale = 65535.f;
    CHECK(!t.draw(++gen));
    t.sh.ps = t.shaders + 2;
    CHECK(!t.draw(++gen));
    t.sh.vs = t.shaders + 1;
    CHECK(!t.draw(++gen));
    t.a.topology = Topology::Points;
    CHECK(!t.draw(gen));
    ++t.a.elements[0].offset;
    CHECK(!t.draw(gen));
    ++t.a.buffers[0].stride;
    CHECK(!t.draw(gen));
    t.bindings_.Reset();
    CHECK(!t.draw(gen));
    t.dynamic_.Reset();
    CHECK(!t.draw(++gen));
    CHECK(!t.draw(0) && !t.draw(0) && !t.draw(++gen));
    CHECK(t.draw(gen));
    std::puts("PASS pipeline changes, invalidation and dynamic writes");
}
"""
with tempfile.TemporaryDirectory(prefix="th4-gpu03-") as tmp:
    exe = Path(tmp) / "pipeline.exe"
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-Iwork/switch",
                    "-x", "c++", "-", "-o", str(exe)], input=cpp.encode("ascii"), env=env, check=True)
    subprocess.run([exe], cwd=tmp, check=True, timeout=15)
