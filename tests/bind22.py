"""Compare both sampler paths with the actual descriptor builder and rollover."""
import os, subprocess, sys, tempfile
from pathlib import Path

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, str(Path("tools").resolve()))
import bind22

s = Path("work/switch/deko.cpp").read_text("ascii")
h = Path("work/switch/gfx_common.h").read_text("ascii")
base = bind22.deko(s, str.replace, reverse=True)
assert base != s and bind22.deko(base, str.replace) == bind22.deko(s, str.replace) == s
try:
    bind22.deko(base + bind22.LOOP, str.replace)
except ValueError:
    pass
else:
    raise AssertionError("Unexpected second sampler loop")


def part(src, a, b):
    i = src.index(a)
    return src[i:src.index(b, i)]


def backend(src, name):
    return "namespace " + name + r""" {
struct DekoBackend {
    struct Core {
        unsigned sampler_descriptors=24;
        Core& config(){return *this;}
        bool WorkOpen(){return true;}
    } core_;
    unsigned sampler_rolls_=0,next_sampler_=2,builds=0,hazards=0;
    std::unordered_map<unsigned,unsigned> samplers_;
    DkSampler slots[24]{};
    unsigned SamplerSlot(const DkSampler& d){
        ++builds;
        assert(next_sampler_<core_.sampler_descriptors);
        slots[next_sampler_]=d;
        return next_sampler_++;
    }
    void BeginWork(){assert(false);}
    void Hazard(bool b){assert(b);++hazards;}
    void ReserveDrawSamplers();
""" + part(src,"    struct SamplerMemo","    uint32_t linear_") + part(
        src,"    uint32_t StageSampler(", "    uint32_t StageSamplerMake(") + r"""
    uint32_t StageSamplerMake(const State&,int,const DrawTextures&,bool);
    [[gnu::noinline]] Handles draw(const State& s,const DrawTextures& stages,bool clamp,uint64_t pgen){
""" + part(src,"    ReserveDrawSamplers();","    phase(kPhSets);") + """
        return tex;
    }
};
""" + part(src,"void DekoBackend::ReserveDrawSamplers()","\n// gone once") + part(
        src,"DkSampler BorderSampler(", "// ---- targets") + "}\n"


cpp = r"""
#include "gpu/shaders.h"
#include <algorithm>
#include <array>
#include <cassert>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <unordered_map>
namespace app {
    struct Settings { uint32_t aniso=2; } cfg;
    unsigned reads=0;
    [[gnu::noipa]] Settings& Get(){
#ifdef COUNT
        ++reads;
#endif
        return cfg;
    }
}
using namespace gpu;
using DkResHandle=uint64_t;
using Handles=std::array<DkResHandle,4>;
DkResHandle dkMakeTextureHandle(unsigned v,unsigned n){return uint64_t(v)<<32|n;}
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
""" + part(h,"template <class View, class Fmt>", "template <class Module>") + """
using DrawTextures=DrawTexturesT<unsigned,unsigned>;
""" + part(h,"float Bits(", "void Color(") + part(h,"uint32_t CmpIndex(", "\n") + "\n" + part(
    h,"constexpr uint32_t kTaddressWrap","bool AnyStageWraps") + part(
    h,"constexpr uint32_t kTexfLinear","uint32_t SimpleState") + part(
    s,"DkWrapMode Wrap(", "\n}") + "\n}\n" + backend(base,"old") + backend(s,"now") + r"""
State state{};
DrawTextures stages{};
template<class Backend>
double bench(unsigned mode){
    Backend b;
    constexpr unsigned count=200000;
    unsigned sum=0;
    using Clock=std::chrono::steady_clock;
    auto t=Clock::now();
    for(unsigned i=0;i<count;i++){
        stages.view[0]=i;
        if(mode==3)state.tss[0][kTssMipLodBias]=i;
        stages.levels[0]=mode==2 ? (i&3)+1 : 2;
        auto h=b.draw(state,stages,mode==2 && (i&4),mode?i+1:1);
        sum+=unsigned(h[i&3]);
    }
    double ns=std::chrono::duration<double,std::nano>(Clock::now()-t).count()/count;
    assert(sum && (mode==3 ? b.builds>=count : b.builds<=16));
    return ns;
}
void verify(){
    old::DekoBackend a;
    now::DekoBackend b;
    State s{};
    DrawTextures st{};
    uint64_t gen=1;
    unsigned draws=0;
    auto check=[&](bool clamp, uint64_t g){
        app::reads=0;
        auto oldBuilds=a.builds;
        auto x=a.draw(s,st,clamp,g);
#ifdef COUNT
        assert(app::reads==4+a.builds-oldBuilds);
#endif
        app::reads=0;
        auto y=b.draw(s,st,clamp,g);
#ifdef COUNT
        assert(app::reads==1+b.builds-oldBuilds);
#endif
        assert(x==y && a.builds==b.builds && a.next_sampler_==b.next_sampler_);
        assert(a.sampler_rolls_==b.sampler_rolls_ && a.hazards==b.hazards);
        assert(!std::memcmp(a.slots,b.slots,sizeof(a.slots)));
        ++draws;
    };
    for(auto& t:s.tss){
        t[kTssAddressU]=kTaddressWrap;
        t[kTssMinFilter]=t[kTssMipFilter]=2;
    }
    for(unsigned i=0;i<4;i++)st.levels[i]=5;
    check(false,gen);
    for(unsigned j=0;j<502;j++){
        st.view[0]=j;
        check(false,gen);
    }
    assert(b.builds==4);
    for(unsigned j=0;j<10000;j++){
        unsigned i=j%4;
        st.view[i]=(j*433u)&255;
        check(j&1,gen);
        app::cfg.aniso=1u<<((j/4)%5);
        check(j&1,gen);
        st.info[i].shadow=(j/8)%3;
        st.levels[i]=j%11==0 ? 65537 : (1+8*((j/4)%2));
        check(j&1,gen);
        s.tss[i][j/4%kTssCount]^=j*2654435761u;
        s.rs[kRsShadowFunc]=0x200+((j/16)&7);
        ++gen;
        check(j&1,j%5 ? gen : 0);
        check(!(j&1),gen);
    }
    assert(b.sampler_rolls_ && b.hazards==b.sampler_rolls_);
    printf("PASS %u draws, %u builds, %u rolls, exact handles and descriptors\n",
           draws,b.builds,b.sampler_rolls_);
}
int main(){
#ifdef COUNT
    verify();
    return 0;
#endif
    for(auto& t:state.tss)t[kTssMipFilter]=t[kTssMinFilter]=2;
    for(unsigned mode:{0,1,2,3}){
        double a[7],b[7];
        for(int i=0;i<7;i++) {
            auto first=[&]{a[i]=bench<old::DekoBackend>(mode);};
            auto second=[&]{b[i]=bench<now::DekoBackend>(mode);};
            if(i&1){second();first();}else{first();second();}
        }
        std::sort(a,a+7);std::sort(b,b+7);
        printf("mode %u ns/draw %.2f -> %.2f\n",mode,a[3],b[3]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-bind22-") as tmp:
    env = dict(os.environ, TEMP=tmp, TMP=tmp, TMPDIR=tmp)
    exe = Path(tmp)/"draw.exe"
    for options in (["-DCOUNT"], []):
        subprocess.run(["g++","-std=c++20","-O2","-Iwork/runtime",*options,"-x","c++","-","-o",exe],
                       input=cpp.encode("ascii"),env=env,check=True)
        subprocess.run([exe],cwd=tmp,env=env,check=True,timeout=25)
