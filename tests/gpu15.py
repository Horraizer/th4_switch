"""Compare generated shader reads, real upload paths and paired bind traces."""
from pathlib import Path
import os, subprocess, tempfile

os.chdir(Path(__file__).resolve().parents[1])
s = Path("work/switch/deko.cpp").read_text("ascii")
h = Path("work/switch/gfx_common.h").read_text("ascii")


def part(a, b, src=s):
    i = src.index(a)
    return src[i:src.index(b, i)]


cpp = r"""
#include "gpu/shaders.h"
#include "gpu/vertex.h"
#include <algorithm>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <regex>
namespace gpu {
using DkGpuAddr=uint64_t;
using DkResHandle=unsigned;
enum DkStage {DkStage_Vertex,DkStage_Fragment};
constexpr unsigned DK_UNIFORM_BUF_ALIGNMENT=256;
bool g_vsc_generation_valid=true;
uint64_t g_vsc_generation=1;
std::atomic<bool> g_reuse_constants{true};
""" + part("constexpr uint32_t kUboRange =", "constexpr DkImageFormat kBgra") + part(
    "struct Upload {", "// ---- the uam worker") + part(
    "template <class Module>", "bool UnitTexcoords(", h) + part(
    "template <class Shaders>\nShaders ClassifyShaders", "void EnsureProgramHash(", h) + part(
    "template <class Shaders>\nstd::string VertexHlsl", "void KeyBlend(", h) + r"""
using Sh=DrawShadersT<const int*>;
struct DekoBackend {
    struct Core { bool upload_cached=true; const Core& config() const {return *this;} } core_;
    std::vector<uint8_t> ring=std::vector<uint8_t>(1024*kUboRange);
    uint64_t upload_gen_=1, const_uploaded_=0, const_reused_=0, upload_bytes_=0;
    size_t cursor=0;
    void roll() {cursor=0; ++upload_gen_; dynamic_.Reset();}
    Upload Reserve(unsigned n,unsigned) {
        if(cursor+n>ring.size()) roll();
        size_t at=cursor; cursor+=n;
        return {0x100000000ull+at,ring.data()+at};
    }
    Upload Constants(const void*,size_t);
""" + part("    struct LastConstants {","    // command recording") + part(
    "    struct Dynamic {","    uint64_t pipeline_hits_") + r"""
    unsigned vbind=0,dbind=0;
    uint64_t bound[2][2]{};
    void dkCmdBufBindUniformBuffer(int,DkStage st,int slot,uint64_t addr,int) {
        assert(addr!=Dynamic::NoVc);
        bound[st][slot]=addr;
        slot?++dbind:++vbind;
    }
    template<bool fast> void draw(const State& s,const Sh& sh,bool compatible,uint64_t dcaddr) {
        if(cursor==ring.size()) roll();
""" + part("    Upload vc{Dynamic::NoVc","    Upload dc{};").replace(
    "if (sh.prog ||", "if (!fast || sh.prog ||") + r"""
        Upload dc{dcaddr,nullptr}; int cmd=0;
        const bool same=compatible&&dynamic_.valid;
""" + part("    const bool set_vc =", "    if (!same || dynamic_.tex").replace(
    "vc.gpu != Dynamic::NoVc &&", "(!fast || vc.gpu != Dynamic::NoVc) &&") + r"""
        dynamic_.valid=true;
        asm volatile("" : : "r"(bound) : "memory");
    }
};
""" + part("Upload DekoBackend::Constants(", "// ---- command recording") + r"""
}
using namespace gpu;
static bool reads(const std::string& src) {
    auto i=src.find("cbuffer DC");
    assert(i!=std::string::npos);
    static const std::regex reg(R"(\bc\s*\[)");
    return std::regex_search(src.substr(i),reg);
}
struct Hooks:ShaderHooks {
    std::string Output() const override {return "outc += c[191];\n";}
};
int main() {
    State s{};
    Assembled a{};
    a.regs=0x209;
    s.vs=std::make_shared<VertexShader>();
    for(unsigned v:{0x142u,0x144u,1u}) {
        s.vs_handle=v;
        a.pretransformed=v==0x144;
        auto sh=ClassifyShaders<Sh>(s,a);
        assert(!sh.prog);
        for(unsigned light:{0u,15u}) {
            sh.fk.light=light; sh.fk.types=0xffff;
            auto src=VertexHlsl(s,a,sh);
            assert(!reads(src)&&!reads(PointsHlsl(src)));
        }
    }
    Sh fixed=ClassifyShaders<Sh>(s,a);
    s.vs->program={0,0,0,1};
    Sh prog=ClassifyShaders<Sh>(s,a);
    assert(prog.prog && reads(VertexHlsl(s,a,prog)));
    PixelKey pk{};
    for(unsigned p:{0u,1u}) {
        pk.programmable=p; pk.count=1; pk.tex[0].kind=kTex2D;
        assert(!reads(PixelHlsl(pk)));
    }
    Hooks hooks;
    g_shader_hooks=&hooks;
    assert(reads(PixelHlsl(pk)));
    g_shader_hooks=nullptr;
    DekoBackend ref,opt;
    auto pair=[&](const Sh& sh,bool same,uint64_t dc) {
        ref.draw<false>(s,sh,same,dc);
        opt.draw<true>(s,sh,same,dc);
        assert(ref.dbind==opt.dbind);
        for(auto b:{&ref,&opt}) for(auto& st:b->bound) {
            assert(st[1]==dc);
            if(sh.prog || g_shader_hooks) {
                auto u=b->last_vsc_.at;
                assert(u && st[0]==u.gpu);
                assert(!std::memcmp(u.cpu,s.vsc.data(),sizeof(s.vsc)));
            }
        }
    };
    for(int i=0;i<128;i++) pair(fixed,false,256);
    assert(ref.vbind==256 && ref.const_uploaded_==1);
    assert(!opt.vbind && !opt.const_uploaded_);
    for(bool tracked:{true,false}) for(bool reuse:{true,false}) {
        g_vsc_generation_valid=tracked; g_reuse_constants=reuse;
        pair(prog,false,256);
        auto n=opt.vbind;
        pair(prog,true,256);
        assert(opt.vbind==n+(reuse?0:2));
        n=opt.vbind;
        for(int i:{0,187,191}) {
            s.vsc[i][3]+=1; ++g_vsc_generation;
            pair(fixed,false,512);
        }
        assert(opt.vbind==n);
        pair(prog,false,512);
        pair(fixed,false,512);
        n=opt.vbind;
        pair(prog,true,512);
        assert(opt.vbind==n+2);
        ref.roll(); opt.roll();
        pair(fixed,true,512);
        g_shader_hooks=&hooks;
        pair(fixed,true,512);
        g_shader_hooks=nullptr;
        pair(prog,false,256);
    }
    g_vsc_generation_valid=true; g_reuse_constants=true;
    puts("PASS fixed, XYZRHW, hooks, program changes, slot rollover, both stages");
    // Stable fixed, changing fixed, one program in 16, stable program.
    constexpr int N=65536;
    for(int mode=0;mode<4;++mode) {
        double t[2][5];
        for(int j=0;j<5;j++) for(int k=0;k<2;k++) {
            bool fast=k^(j&1);
            auto& b=fast?opt:ref;
            b.roll(); b.vbind=0; b.upload_bytes_=0;
            auto start=std::chrono::steady_clock::now();
            for(int i=0;i<N;i++) {
                bool change=mode==1 || (mode==2 && i%16==1);
                if(change) {s.vsc[187][0]+=1; ++g_vsc_generation;}
                auto& sh=(mode==3 || (mode==2 && i%16==0))?prog:fixed;
                bool same=i%4 && !(mode==2 && i%16==1);
                if(fast) b.draw<true>(s,sh,same,256);
                else b.draw<false>(s,sh,same,256);
            }
            auto dt=std::chrono::steady_clock::now()-start;
            t[fast][j]=std::chrono::duration<double,std::nano>(dt).count()/N;
            if(mode<2 && fast) assert(!b.upload_bytes_ && !b.vbind);
        }
        if(mode==1) assert(ref.upload_bytes_==N*sizeof(s.vsc));
        if(mode==3) assert(ref.upload_bytes_==opt.upload_bytes_ && ref.vbind==opt.vbind);
        for(auto& row:t) std::sort(row,row+5);
        printf("mode=%d ns/draw %.2f -> %.2f b0 binds %u -> %u bytes %llu -> %llu\n",
            mode,t[0][2],t[1][2],ref.vbind,opt.vbind,ref.upload_bytes_,opt.upload_bytes_);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-gpu15-") as tmp:
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    exe = Path(tmp) / "test.exe"
    subprocess.run(["g++","-std=c++20","-O2","-Iwork/runtime","-x","c++","-",
                    "work/runtime/gpu/shaders.cpp","-o",str(exe)],
                   input=cpp.encode("ascii"),env=env,check=True)
    subprocess.run([exe],cwd=tmp,env=env,check=True,timeout=30)
