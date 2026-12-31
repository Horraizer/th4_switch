"""Compile the generated format resolver and sampler with a descriptor sink."""
from pathlib import Path
import os, subprocess, tempfile

os.chdir(Path(__file__).resolve().parents[1])
s = Path("work/switch/deko.cpp").read_text("ascii")
h = Path("work/switch/gfx_common.h").read_text("ascii")
r = Path("work/runtime/gpu/texture.cpp").read_text("ascii")
old = Path("refs/fnr/sdk/runtime/gpu/texture.cpp").read_text("utf-8-sig")


def part(src, begin, end):
    i = src.index(begin)
    return src[i:src.index(end, i)]


def fn(src, start):
    return part(src, start, "\n}") + "\n}\n"


cpp = r"""
#include "gpu/texture.h"
#include "gpu/shaders.h"
#include <array>
#include <cassert>
#include <cstring>
#include <cstdio>
#include <cmath>
#include <algorithm>
namespace kernel {
    uint32_t words[6]{};
    uint32_t R32(unsigned a){return words[a/4];}
}
namespace mem { unsigned VirtualFromPhysical(unsigned p){return p;} }
namespace app { struct C { unsigned aniso=0; } cfg; C& Get(){return cfg;} }
namespace gpu {
""" + part(r, "const FormatInfo kUnknown", "uint32_t Log2(") + """
namespace ref {
""" + part(old, "const FormatInfo& Format(", "bool DescribeSurface(") + """
}
""" + part(r, "const FormatInfo& Format(", "bool DescribeSurface(") + part(
    h,"template <class View, class Fmt>", "template <class Module>") + fn(
    h,"float Bits(") + fn(h,"uint32_t CmpIndex(") + part(
    h,"constexpr uint32_t kTaddressWrap","bool AnyStageWraps") + part(
    h,"constexpr uint32_t kTexfLinear","uint32_t SimpleState") + """
using DrawTextures=DrawTexturesT<unsigned,unsigned>;
using DkWrapMode=int;
using DkCompareOp=int;
enum { DkWrapMode_Repeat,DkWrapMode_MirroredRepeat,DkWrapMode_ClampToEdge,
       DkWrapMode_ClampToBorder,DkFilter_Linear,DkFilter_Nearest,
       DkMipFilter_Linear,DkMipFilter_Nearest };
struct DkSampler {
    int minFilter,magFilter,mipFilter,wrapMode[3],compareEnable,compareOp;
    float maxAnisotropy,lodBias,lodClampMin,lodClampMax;
    struct {float value_f;} borderColor[4];
};
void dkSamplerDefaults(DkSampler* p){*p={};}
""" + fn(s,"DkWrapMode Wrap(") + """
struct DekoBackend {
    std::vector<DkSampler> slots;
    unsigned SamplerSlot(const DkSampler& d){slots.push_back(d);return slots.size()-1;}
""" + part(s,"    struct SamplerMemo", "    uint32_t linear_") + part(
    s,"    uint32_t StageSampler(", "    uint32_t StageSamplerMake(") + """
    unsigned StageSamplerMake(const State&,int,const DrawTextures&,bool);
};
""" + part(s,"DkSampler BorderSampler(", "// ---- targets") + r"""
}
using namespace gpu;
int main(){
    for(unsigned f=0;f<=256;++f){
        assert(&gpu::Format(f)==&ref::Format(f));
        if(f==256)break;
        for(unsigned size:{0u,0x1002803Fu}){
            kernel::words[1]=0x40000;
            kernel::words[2]=113;
            kernel::words[4]=(f<<8)|0x78650034;
            kernel::words[5]=size;
            TextureDesc a{},b{};
            assert(gpu::Describe(4,a)&&ref::Describe(4,b));
            assert(a.data==b.data&&a.format==b.format&&a.width==b.width&&a.height==b.height&&
                a.pitch==b.pitch&&a.levels==b.levels&&a.depth==b.depth&&a.cube==b.cube&&a.linear==b.linear);
        }
    }
    assert(&gpu::Format(~0u)==&kUnknown);
    DekoBackend cached,direct;
    State s{};
    DrawTextures st;
    uint64_t gen=1;
    auto check=[&](int i,bool clamp,uint64_t g){
        auto a=cached.StageSampler(s,i,st,clamp,g);
        auto b=direct.StageSamplerMake(s,i,st,clamp);
        assert(!std::memcmp(&cached.slots.at(a),&direct.slots.at(b),sizeof(DkSampler)));
    };
    auto& t=s.tss[0];
    t[kTssAddressU]=1;
    t[kTssMaxMipLevel]=10;
    t[kTssMinFilter]=t[kTssMipFilter]=2;
    for(int j=0;j<1024;++j){
        t[kTssColorOp]=j;
        st.levels[0]=1+((j>>1)&1);
        check(0,j&1,++gen);
    }
    assert(cached.slots.size()==4);
    st.levels[0]=9; check(0,false,gen);
    st.levels[0]=1; check(0,false,gen);
    st.levels[0]=65537; check(0,false,gen);
    st.levels[0]=1; check(0,false,gen);
    t[kTssBorderColor]=0xffffffffu; check(0,false,++gen);
    t[kTssAddressU]=3; check(0,false,0);
    t[kTssMipLodBias]=0x3f800000; check(0,false,0);
    st.levels[0]=2;check(0,true,gen);
    app::cfg.aniso=8;check(0,true,gen);
    st.info[0].shadow=1;check(0,true,gen);
    s.rs[kRsShadowFunc]=0x201;check(0,true,++gen);
    for(int i=0;i<4;++i){
        st.levels[i]=5;
        for(unsigned k=0;k<kTssCount;++k){
            s.tss[i][k]^=0xffffffffu;
            check(i,false,++gen);
            check(i,false,gen);
        }
    }
    puts("PASS all formats, 1024 draws -> 4 sampler builds, collisions and dynamic state");
}
"""
with tempfile.TemporaryDirectory(prefix="th4-gpu07-") as tmp:
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    exe = Path(tmp)/"test.exe"
    subprocess.run(["g++","-std=c++20","-O2","-Iwork/runtime","-x","c++","-","-o",str(exe)],
                   input=cpp.encode("ascii"),env=env,check=True)
    subprocess.run([exe],cwd=tmp,env=env,check=True,timeout=15)
