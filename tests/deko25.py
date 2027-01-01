"""Differential replay of the actual fixed constant builder before and after deko25."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import deko25

new = Path("work/switch/deko.cpp").read_text("ascii")
h = Path("work/switch/gfx_common.h").read_text("ascii")
edit = str.replace
old = deko25.deko(new, edit, reverse=True)
assert old != new and deko25.deko(old, edit) == deko25.deko(new, edit) == new
deko25.check(h, "void FillTransformConstants(", "void LightToView(",
             "2fff4246d4210473c8998d68ae5a7e6e89b9c46ff87906cbb6884abe915c7aa7")
for bad in ("data.fog", "c.wvp", "void Retain"):
    try:
        deko25.deko(new.replace(bad, "changed"), edit)
    except ValueError:
        continue
    raise AssertionError("missed drift: " + bad)


def part(src, a, b):
    i = src.index(a)
    return src[i:src.index(b, i)]


def renderer(src, name):
    return "template<bool audit> struct " + name + " : Common {\n" + part(
        src, "    struct DrawScratch {", "    struct LastConstants") + part(
        src, "    struct TransformMemo {", "    std::unordered_map<uint64_t, Tex>").replace(
        "FillTransformConstants(s, size, c);", "if constexpr (audit) ++fills; FillTransformConstants(s, size, c);") + \
        "void init() {\n" + part(src, deko25.INIT, "    guest_w_ = width;")[len(deko25.INIT):] + \
        "}\n[[gnu::noinline]] void build(const State& s, bool dc_same=false){\n" + part(
        src, "    DrawConstants& c = draw_scratch_", "    phase(kPhConstants);") + r"""
        asm volatile("" : : "r"(&c) : "memory");
    }
};
"""


cpp = r"""
#include "gpu/shaders.h"
#include "gpu/texture.h"
#include <cassert>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <algorithm>
namespace gpu {
static unsigned fills;
""" + part(h, "float Bits(", "// ---- DXT") + part(
    h, "template <class View, class Fmt>", "// ---- what") + part(
    h, "uint32_t SimpleState(", "// FNR3:") + part(
    h, "constexpr float kAlphaTestAlways", "struct GuestRect") + r"""
bool Describe(unsigned x, TextureDesc& d){d.width=x; d.height=64; return true;}
float WideView(unsigned,unsigned,float x,float y){return x/y;}
enum class Topology { Points, Triangles };
struct Common {
    struct Target { unsigned w=1280,h=720,gw=640,gh=480; } rt, *draw_rt_=&rt, *draw_ds_=nullptr;
    float scale_x_=2,scale_=1.5f;
    GuestExtent size{640,480};
    struct {Topology topology=Topology::Triangles;} a;
    DrawShadersT<int> sh;
    DrawTexturesT<unsigned,unsigned> stages;
    Common(){sh.fixed_transform=true;}
};
""" + renderer(old, "Before") + renderer(new, "After") + r"""
}
using namespace gpu;
static State state(){
    State s;
    s.viewport.w=640; s.viewport.h=480; s.vs_handle=0x142;
    for(auto& m:s.transforms) for(int i:{0,5,10,15}) m[i]=1;
    for(auto& l:s.lights) l.fill(0x3f000000);
    return s;
}
template<class Backend>
double bench(int mode){
    Backend b;
    State s=state();
    b.init();
    b.build(s);
    constexpr int N=120000;
    auto t=std::chrono::steady_clock::now();
    for(int i=1;i<=N;++i){
        s.textures[0]=64+(i&1);
        if(mode==1)s.transforms[16][12]=float(i);
        if(mode==2)s.transforms[256][12]=float(i);
        b.build(s);
    }
    return std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-t).count()/N;
}
int main(){
    Before<true> a; After<true> b;
    a.init(); b.init();
    auto s=state();
    auto check=[&](bool fixed=true,bool skip=false){
        a.sh.fixed_transform=b.sh.fixed_transform=fixed;
        a.build(s,skip); b.build(s,skip);
        assert(!std::memcmp(&a.draw_scratch_.data,&b.draw_scratch_.data,sizeof(DrawConstants)));
    };
    check();
    for(unsigned i=0;i<1000;++i){
        s.textures[0]=64+(i&1); check(); check(true,true);
    }
    fills=0;
    for(unsigned i=0;i<256;++i){
        auto& x=s.transforms[16+(i/16)%4][i%16];
        x+=0.125f;
        check();
    }
    assert(fills==256);
    printf("PASS 256 UV-only edits: old 256 full transforms, new 0\n");
    for(unsigned i:{256,2,3,16,17,18,19})for(float& v:s.transforms[i]){
        v+=1.25f; check(); check(false); check();
        v=-0.0f; check(); v=0.f; check();
    }
    unsigned nan=0x7fc05555;
    std::memcpy(&s.transforms[18][13],&nan,4); check();
    ++nan; std::memcpy(&s.transforms[18][13],&nan,4); check();
    s.transforms[18][13]=0;
    check(); check(false); check(false,true); check();
    s.transforms[256].fill(0); check();
    for(auto p:{&s.viewport.x,&s.viewport.y,&s.viewport.w,&s.viewport.h}){++*p;check();}
    s.viewport.min_z=.25f; check(); s.viewport.max_z=.875f; check();
    a.size.w=b.size.w=320;check();a.size.h=b.size.h=240;check();
    for(unsigned i=0;i<2000;++i){
        a.sh.fk.types=b.sh.fk.types=(i*97)&0xffff;
        s.transforms[17][7]=float(i);
        if(i%7==0)s.transforms[2][4]=-float(i);
        s.rs[kRsAmbient]=i;
        s.vattr[0][2]=float(i);
        check(i%5!=0);
    }
    DrawConstants other{},expected{};
    FillTransformConstants(s,b.size,expected);
    b.transform_memo_.Fill(s,b.size,other);
    assert(!b.transform_memo_.persistent && !std::memcmp(&expected,&other,sizeof(other)));
    check(); b.init(); check();
    puts("PASS all bytes, fixed/program transitions, viewport, signed zeros, NaN, singular, scratch change");
    for(int mode=0;mode<3;++mode){
        double x[7],y[7];
        for(int j=0;j<7;++j){
            if(j%2)y[j]=bench<After<false>>(mode);
            x[j]=bench<Before<false>>(mode);
            if(!(j%2))y[j]=bench<After<false>>(mode);
        }
        std::sort(x,x+7);std::sort(y,y+7);
        printf("host ns/build %s old %.2f new %.2f\n",mode==0?"static":mode==1?"UV":"world",x[3],y[3]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="deko25-") as tmp:
    exe = Path(tmp) / "probe.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-ffp-contract=off", "-fno-strict-aliasing",
                    "-Iwork/runtime", "-x", "c++", "-", "-o", exe], input=cpp.encode("ascii"), check=True)
    subprocess.run([exe], timeout=20, check=True)
