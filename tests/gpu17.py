"""Compare both production texture routes and exercise target filter lifetimes."""
import os, subprocess, sys, tempfile
from pathlib import Path

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, str(Path("tools").resolve()))
import gpu17

s = Path("work/switch/deko.cpp").read_text("ascii")
h = Path("work/switch/gfx_common.h").read_text("ascii")
base = gpu17.deko(s, str.replace, reverse=True)
assert base != s and gpu17.deko(base, str.replace) == gpu17.deko(s, str.replace) == s
try:
    gpu17.deko(base + "\ntargets_.emplace(0, Target{});", str.replace)
except ValueError:
    pass
else:
    raise AssertionError("unreviewed insertion")


def part(src, a, b):
    i = src.index(a)
    return src[i:src.index(b, i)]


def backend(src, name):
    body = part(src, "uint32_t DekoBackend::BindTexture(", "bool DekoBackend::BindStageTextures(")
    memo = part(src, "    struct TargetBits {", gpu17.MAP) if src == s else ""
    add = part(src, gpu17.ADD, "    ref = std::move(t);")
    clear = part(src, gpu17.CLEAR, "    draw_rt_ = draw_ds_ = nullptr;")
    return ("struct " + name + " : Model {\n" + memo +
            "void put(uint64_t key, Target t){\n" + add + "    ref=t;\n}\n" +
            "void reset(){\n" + clear + "}\n" + body.replace("DekoBackend::", "") + "};\n")


cpp = r"""
#include "gpu/texture.h"
#include "gpu/shaders.h"
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <unordered_map>
namespace gpu {
TextureDesc input;
bool Describe(unsigned h,TextureDesc& d){d=input;return h!=2;}
const FormatInfo& Format(unsigned f) {
    static const FormatInfo formats[]={{}, {"BC",8,false,true,false,Host::BC1},
                                        {"Z",4,false,false,true,Host::R32F}};
    return formats[f];
}
""" + part(h,"template <class View, class Fmt>","template <class Module>") + part(
    h,"TexKind TextureKind(","template <class Tex>") + part(
    h,"uint64_t TargetMapKey(","\n") + r"""
using DrawTextures=DrawTexturesT<unsigned,unsigned>;
using Target=unsigned;
constexpr unsigned kBgra=17;
struct Model {
    void* stage_img_[4]{};
    std::unordered_map<uint64_t,Target> targets_;
    unsigned BindTargetTexture(const State&,int,const TextureDesc&,Target t,bool,DrawTextures&){return t;}
    unsigned BindGuestTexture(const State&,int,const TextureDesc&,const FormatInfo&,DrawTextures&){return 1;}
};
""" + backend(base,"Old") + backend(s,"New") + r"""
}
using namespace gpu;
State state;
template<class B> double bench(B& b,unsigned mode) {
    constexpr unsigned N=300000;
    DrawTextures d;
    input.format=mode==1;
    auto start=std::chrono::steady_clock::now();
    for(unsigned i=0;i<N;i++) {
        input.data=mode==2?0x80000000u+(i&7)*4096:0x81000000u+((i*73)&255)*4352;
        auto v=b.BindTexture(state,0,d);
        asm volatile("" : : "r"(v),"m"(d) : "memory");
    }
    return std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-start).count()/N;
}
int main() {
    Old a; New b;
    auto put=[&](uint64_t k,unsigned v){
        a.put(k,v); b.put(k,v); assert(b.target_bits_.Maybe(k));
    };
    auto check=[&] {
        DrawTextures x,y;
        auto u=a.BindTexture(state,0,x);
        assert(b.BindTexture(state,0,y)==u);
        assert(x.fmt[0]==y.fmt[0] && x.levels[0]==y.levels[0] && x.info[0].kind==y.info[0].kind);
        return u;
    };
    state.textures[0]=2; assert(!check());
    state.textures[0]=1;
    input.data=64;
    assert(check()==1);
    put(128,11);put(129,12);
    assert(check()==11);
    input.format=2; assert(check()==12);
    input.depth=3; assert(check()==1);
    input.depth=1; input.cube=true; assert(check()==1);
    input.cube=false; input.format=1; assert(check()==1);
    input.format=0;
    unsigned other=256;
    while(b.target_bits_.Index(other)!=b.target_bits_.Index(128)) other+=2;
    put(other,13);
    a.targets_.erase(128); b.targets_.erase(128);
    assert(b.target_bits_.Maybe(128) && check()==1);
    input.data=other/2; assert(check()==13);
    for(unsigned i=0;i<2048;i++) put(uint64_t(i)*8192,100+i);
    for(unsigned i=0;i<2048;i++){
        input.data=i*4096; assert(check()==100+i);
        input.format=1; assert(check()==1);
        input.format=0;
    }
    a.reset(); b.reset();
    for(auto w:b.target_bits_.words) assert(!w);
    assert(check()==1);
    puts("PASS color/depth, collisions, removal, rehash, clear, cube, volume, BC");
    Old old; New opt;
    for(unsigned i=0;i<12;i++){
        auto k=TargetMapKey(0x80000000u+i*4096,false);
        old.put(k,i+10); opt.put(k,i+10);
    }
    int probes=0;
    for(unsigned i=0;i<256;i++) probes+=opt.target_bits_.Maybe(TargetMapKey(0x81000000u+i*4352,false));
    printf("2D guest probes %d/256\n",probes);
    assert(probes<256);
    // 2D guest, block-compressed guest, live render target.
    for(unsigned mode:{0u,1u,2u}) {
        double t[2][7];
        for(int j=0;j<7;j++) for(int k=0;k<2;k++) {
            int m=k^(j&1);
            t[m][j]=m?bench(opt,mode):bench(old,mode);
        }
        for(auto& row:t)std::sort(row,row+7);
        printf("mode=%u ns/route %.2f -> %.2f\n",mode,t[0][3],t[1][3]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-gpu17-") as tmp:
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    exe = Path(tmp) / "test.exe"
    subprocess.run(["g++","-std=c++20","-O2","-Iwork/runtime","-x","c++","-",
                    "-o",str(exe)],input=cpp.encode("ascii"),env=env,check=True)
    subprocess.run([exe],cwd=tmp,env=env,check=True,timeout=30)
