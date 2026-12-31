"""Exercise generated constant builds against the previous clear-and-fill path."""
from pathlib import Path
import os, subprocess, tempfile

os.chdir(Path(__file__).resolve().parents[1])
s = Path("work/switch/deko.cpp").read_text("ascii")
h = Path("work/switch/gfx_common.h").read_text("ascii")


def part(src, a, b):
    i = src.index(a)
    return src[i:src.index(b, i)]


body = part(s, "    DrawConstants& c = draw_scratch_", "    phase(kPhConstants);")
ref = body.replace("DrawConstants& c = draw_scratch_.data;", "DrawConstants c;").replace(
    "draw_scratch_.Begin(sh.fixed_transform, sh.fixed_transform ? sh.fk.types : 0);",
    "std::memset(&c, 0, cbytes);").replace("draw_scratch_.Combiner(s);", "FillCombinerConstants(s, c);")
assert "draw_scratch_" not in ref
cpp = r"""
#include "gpu/shaders.h"
#include "gpu/texture.h"
#include <cassert>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
namespace gpu {
""" + part(h, "float Bits(", "// ---- DXT") + part(
    h, "template <class View, class Fmt>", "// ---- what") + part(
    h, "uint32_t SimpleState(", "// FNR3:") + part(
    h, "constexpr float kAlphaTestAlways", "struct GuestRect") + r"""
bool Describe(unsigned x, TextureDesc& d) {
    d.width = x; d.height = 17;
    return x != 7;
}
float WideView(unsigned, unsigned, float x, float y) { return y/x; }
enum class Topology { Points, Triangles };
struct Backend {
    struct Target { unsigned w=960,h=540,gw=640,gh=480; } rt, *draw_rt_=&rt, *draw_ds_=nullptr;
    float scale_x_=1.5f, scale_=1;
    GuestExtent size{640,480};
    struct { Topology topology = Topology::Triangles; } a;
    DrawShadersT<int> sh;
    DrawTexturesT<unsigned,unsigned> stages;
""" + part(s, "    struct DrawScratch", "    struct LastConstants") + part(
    s, "    struct TransformMemo", "    std::unordered_map<uint64_t, Tex>") + r"""
    void old(const State& s, void* dst) {
        constexpr bool dc_same=false;
""" + ref + r"""
        if (dst) std::memcpy(dst,&c,cbytes);
        asm volatile("" : : "r"(&c) : "memory");
    }
    void current(const State& s, bool dc_same=false) {
""" + body + r"""
        asm volatile("" : : "r"(&c) : "memory");
    }
};
}
using namespace gpu;
int main() {
    State s;
    Backend b;
    for(auto& m:s.transforms) for(int i:{0,5,10,15}) m[i]=1;
    for(auto& l:s.lights) l.fill(0x3f000000);
    auto check=[&] {
        DrawConstants ref;
        b.old(s,&ref);
        b.current(s);
        size_t n=DrawConstantBytes(b.sh.fixed_transform);
        assert(!std::memcmp(&ref,&b.draw_scratch_.data,n));
        s.rs[kRsTextureFactor]^=0xffffffffu;
        b.current(s,true);
        s.rs[kRsTextureFactor]^=0xffffffffu;
        assert(!std::memcmp(&ref,&b.draw_scratch_.data,n));
    };
    check();
    b.sh.fixed_transform=true;
    b.sh.fk.types=0xffff;
    b.a.topology=Topology::Points;
    s.rs[kRsFogEnable]=1;
    s.rs[kRsFogDensity]=0x3f800000;
    for(int i=0;i<4;++i) {
        s.textures[i]=32+i;
        b.stages.rt[i]=true;
        b.stages.k[i]=1.5f;
        b.stages.wide[i]=2;
        b.stages.blur[i]=i&1;
    }
    check();
    b.sh.fk.types=0x4001;
    check();
    b.sh.fixed_transform=false;
    b.a.topology=Topology::Triangles;
    s.rs[kRsFogEnable]=0;
    s.textures={0,7,64,0};
    b.stages={};
    check();
    b.sh.fixed_transform=true;
    b.sh.fk.types=0;
    check();
    for(unsigned base:{kMPsConstant0,kMPsConstant1,kMPsFinalConstant0}) {
        for(int i=0;i<(base==kMPsFinalConstant0?2:8);++i) {
            s.simple[(base>>2)+i]=0xab123400+i;
            check();
            s.rs[kRsTextureFactor]+=0x01122334;
            check();
        }
    }
    for(unsigned i=0;i<2048;++i) {
        b.sh.fixed_transform=(i%3)!=0;
        b.sh.fk.types=(i*31337)&0xffff;
        s.vattr[i%16][0]=float(i);
        s.tss[i%4][kTssBumpEnvLOffset]=i*1234567;
        s.material[i%17]=float(i);
        s.rs[kRsAmbient]=i*901;
        s.transforms[256][12]=float(i);
        s.textures[i%4]=i%31;
        check();
    }
    puts("PASS active bytes, all combiner words, lights, points, fog, textures, fixed transitions");
    b.sh.fixed_transform=true;
    b.sh.fk.types=0;
    check();
    for(bool changing:{false,true}) for(bool cached:{false,true}) {
        auto t=std::chrono::steady_clock::now();
        for(unsigned i=0;i<200000;++i) {
            s.textures[0]=64+(i&1);
            if(changing) s.simple[kMPsConstant0>>2]=i;
            if(cached) b.current(s);
            else b.old(s,nullptr);
        }
        double ns=std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-t).count();
        printf("host fixed changing_pc=%d scratch=%d %.1f ns/build\n",changing,cached,ns/200000);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-gpu11-") as tmp:
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    exe = Path(tmp) / "test.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-x", "c++", "-", "-o", str(exe)],
                   input=cpp.encode("ascii"), env=env, check=True)
    subprocess.run([exe], cwd=tmp, env=env, check=True, timeout=15)
