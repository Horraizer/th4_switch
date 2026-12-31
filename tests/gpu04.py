"""Exercise the generated shader and sampler reuse decisions."""
from pathlib import Path
import os, subprocess, tempfile

os.chdir(Path(__file__).resolve().parents[1])
s = Path("work/switch/deko.cpp").read_text("ascii")
h = Path("work/switch/gfx_common.h").read_text("ascii")
r = Path("work/runtime/gpu/shaders.cpp").read_text("ascii")

def part(src, begin, end):
    i = src.index(begin)
    return src[i:src.index(end, i)]

cpp = """
#include "gpu/vertex.h"
#include "gpu/shaders.h"
#include <cassert>
#include <cstdio>
#include <cstring>
#include <algorithm>
namespace app { struct Config { unsigned aniso=1; } cfg; Config& Get(){return cfg;} }
namespace gpu {
bool g_vsc_generation_valid=true;
uint64_t g_state_generation=1;
""" + part(r,"uint64_t Hash(", "PixelKey MakePixelKey") + part(r,"FixedKey MakeFixedKey(", "// D3D's fixed") + part(
    h,"template <class View, class Fmt>", "struct GuestExtent") + part(
    h,"template <class Shaders>\nShaders ClassifyShaders", "template <class Shaders>\nstd::string VertexHlsl") + """
using DrawShaders=DrawShadersT<const int*>;
using DrawTextures=DrawTexturesT<unsigned,unsigned>;
struct DekoBackend {
    int calls=0, slots=0;
    bool fail=false;
    void EnsureVertexShader(const State&,const Assembled&,DrawShaders& sh) {
        ++calls; sh.vh=sh.vkey; sh.vs=fail?nullptr:&calls;
    }
    unsigned StageSamplerMake(const State&,int,const DrawTextures&,bool){return ++slots;}
""" + part(s,"    struct VertexMemo", "    struct PixelMemo") + part(
    s,"    struct SamplerMemo", "    uint32_t linear_") + part(
    s,"    uint32_t StageSampler(", ";") + """;
    void draw(const State& s,const Assembled& a) {
""" + part(s,"    const uint64_t pgen =", "    phase(kPhShaders)") + """
        auto ref=ClassifyShaders<DrawShaders>(s,a);
        assert(sh.vkey==VertexKey(s,a,ref) && sh.vh==sh.vkey && !sh.ps);
        assert(sh.fixed_transform==ref.fixed_transform && !memcmp(&sh.fk,&ref.fk,sizeof(sh.fk)));
    }
};
""" + part(s,"uint32_t DekoBackend::StageSampler(", "uint32_t DekoBackend::StageSamplerMake(") + """
}
int main() {
    using namespace gpu;
    DekoBackend t;
    State s{}; Assembled a{};
    s.vs_handle=0x142; a.regs=0x209; a.buffer_count=1; a.strip=true; a.buffers[0].stride=24;
    for (int i=0;i<502;i++) {
        s.streams[0]={unsigned(i+1),24};
        s.vsc[0][0]=float(i);
        t.draw(s,a);
    }
    assert(t.calls==1);
    auto check=[&](int n){t.draw(s,a);assert(t.calls==n);};
    ++g_state_generation; s.textures[0]=3; check(1);
    ++g_state_generation; s.tss[1][kTssTexCoordIndex]=1; check(2);
    ++a.decode; check(3); ++a.regs; check(4);
    a.pretransformed=true; check(5); a.strip=false; a.topology=Topology::Points; check(6);
    ++g_state_generation; s.vs_handle=0x144; check(7);
    ++g_state_generation; s.vs_handle=1; check(8); check(9);
    ++g_state_generation; s.vs_handle=0x142; t.fail=true; check(10);
    t.fail=false; check(11); check(11);
    g_vsc_generation_valid=false; check(12); check(13);
    DrawTextures d;
    auto slot=[&](int gen,bool clamp=false){return t.StageSampler(s,0,d,clamp,gen);};
    assert(slot(1)==1 && slot(1)==1 && slot(2)==1 && slot(2,true)==2);
    d.levels[0]++; assert(slot(2,true)==3);
    d.info[0].shadow=1; assert(slot(2,true)==4);
    ++app::cfg.aniso; assert(slot(2,true)==5);
    ++s.tss[0][kTssAddressU]; assert(slot(3,true)==6);
    ++s.tss[0][kTssAddressU]; assert(slot(0,true)==7);
    ++s.tss[0][kTssAddressU]; assert(slot(0,true)==8);
    puts("PASS 502 stream draws, 1 VS lookup, key and sampler invalidation");
}
"""
with tempfile.TemporaryDirectory(prefix="th4-gpu04-") as tmp:
    exe = Path(tmp)/"trace.exe"
    env = dict(os.environ,TMP=tmp,TEMP=tmp,TMPDIR=tmp)
    subprocess.run(["g++","-std=c++20","-O2","-Iwork/runtime","-x","c++","-","-o",str(exe)],
                   input=cpp.encode("ascii"),env=env,check=True)
    subprocess.run([exe],cwd=tmp,check=True,timeout=15)
