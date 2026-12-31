"""Check read bounds against generated shaders and drive real uniform cache calls."""
from pathlib import Path
import os, subprocess, tempfile

os.chdir(Path(__file__).resolve().parents[1])
s = Path("work/switch/deko.cpp").read_text("ascii")


def part(a,b):
    i = s.index(a)
    return s[i:s.index(b,i)]


cpp = r"""
#include "gpu/shaders.h"
#include "gpu/vertex.h"
#include <algorithm>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
namespace gpu {
using DkGpuAddr=uint64_t;
constexpr unsigned DK_UNIFORM_BUF_ALIGNMENT=256;
bool g_vsc_generation_valid=true;
uint64_t g_state_generation=1;
std::atomic<bool> g_reuse_constants{true};
""" + part("constexpr uint32_t kUboRange =", "constexpr DkImageFormat kBgra") + part(
    "struct Upload {", "// ---- the uam worker") + r"""
struct DekoBackend {
    struct Core {
        bool upload_cached=true;
        const Core& config() const {return *this;}
    } core_;
    std::vector<uint8_t> ring=std::vector<uint8_t>(4096*kUboRange);
    uint64_t upload_gen_=1, const_uploaded_=0, const_reused_=0, upload_bytes_=0;
    size_t cursor=0;
    Upload Reserve(unsigned n,unsigned) {
        if(cursor+n>ring.size()) {cursor=0; ++upload_gen_;}
        size_t at=cursor; cursor+=n;
        return {0x100000000ull+at,ring.data()+at};
    }
    Upload Constants(const void*,size_t);
""" + part("    struct LastConstants {", "    // command recording") + r"""
    struct { Topology topology=Topology::Triangles; } a;
    struct { bool fixed_transform=true; FixedKey fk{}; } sh;
    void *draw_rt_=nullptr,*draw_ds_=nullptr;
    Upload draw(const DrawConstants& c) {
""" + part("    const DcKey dkey{", "    GuestExtent size;") + r"""
        const auto cbytes=DrawConstantBytes(sh.fixed_transform);
""" + part("    Upload dc{};\n    if (dc_same)", "    bool static_uv") + r"""
        return dc;
    }
};
""" + part("Upload DekoBackend::Constants(", "// ---- command recording") + r"""
}
using namespace gpu;
static std::string body(const std::string& src) {
    auto p=src.find("float4 lt[56];");
    assert(p!=std::string::npos);
    return src.substr(p+14);
}
static void shader(const FixedKey& f) {
    auto text=body(FixedVertexHlsl(0x209,false,0,f));
    size_t n=offsetof(DrawConstants,tm);
    for(auto name:{"tm[","lt["}) {
        size_t p=0;
        while((p=text.find(name,p))!=std::string::npos) {
            p+=3;
            auto i=std::strtoul(text.c_str()+p,nullptr,10);
            assert(text[p]>='0' && text[p]<='9');
            n=std::max(n,name[0]=='t'?offsetof(DrawConstants,tm)+(i+1)*64:
                                      offsetof(DrawConstants,lt)+(i+1)*16);
        }
    }
    if(text.find("mat[")!=std::string::npos || text.find("amb.rgb")!=std::string::npos)
        n=std::max(n,offsetof(DrawConstants,lt));
    assert(DekoBackend::DcKey::FixedEnd(f)>=n);
}
int main(){
    using Key=DekoBackend::DcKey;
    FixedKey f;
    shader(f);
    assert(Key::FixedEnd(f)==offsetof(DrawConstants,tm));
    for(int i=0;i<4;++i) for(unsigned c=0;c<=7;++c) {
        f={}; f.tex[i]=(c<<8)|0x830; shader(f);
        assert(Key::FixedEnd(f)==offsetof(DrawConstants,tm)+(c?(i+1)*64:0));
    }
    for(unsigned types=0;types<=65535;++types) {
        f={}; f.light=15; f.types=types;
        unsigned count=0;
        for(unsigned t=types;t;t>>=2) ++count;
        assert(Key::FixedEnd(f)==offsetof(DrawConstants,lt)+count*112);
        if(!(types%257)) shader(f);
    }
    for(unsigned i=0;i<8;++i) for(unsigned k:{1u,2u,3u}) {
        f.types=k<<(2*i); shader(f);
    }
    for(unsigned mode:{0u,1u}) {
        PixelKey pk{}; pk.programmable=mode; pk.fog=1; pk.count=8;
        auto ps=body(PixelHlsl(pk));
        for(auto name:{"tm[","lt[","mat[","amb.rgb"}) assert(ps.find(name)==std::string::npos);
    }
    ShaderHooks hooks;
    g_shader_hooks=&hooks;
    assert(Key::FixedEnd({})==sizeof(DrawConstants));
    g_shader_hooks=nullptr;
    DekoBackend b;
    DrawConstants c{};
    auto check=[&](size_t n,bool hit) {
        auto prev=b.const_reused_;
        auto u=b.draw(c);
        assert(b.const_reused_==prev+hit && b.last_dc_.bytes==n && !std::memcmp(u.cpu,&c,n));
    };
    size_t lit=sizeof(c), unlit=offsetof(DrawConstants,tm);
    for(bool cached:{true,false}) {
        b.core_.upload_cached=cached;
        ++b.upload_gen_;
        b.sh={};
        check(unlit,false);
        g_shader_hooks=&hooks; check(lit,false);
        g_shader_hooks=nullptr; check(unlit,false);
        c.lt[7][6][3]+=1;
        ++g_state_generation; check(unlit,true);
        c.wvn[15]+=1;
        ++g_state_generation; check(unlit,false);
        b.sh.fk.tex[3]=0x100;
        c.tm[3][15]+=1;
        check(offsetof(DrawConstants,mat),false);
        ++g_state_generation; c.tm[3][15]+=1; check(offsetof(DrawConstants,mat),false);
        b.sh.fk.light=1; check(offsetof(DrawConstants,lt),false);
        ++g_state_generation; c.amb[3]+=1; check(offsetof(DrawConstants,lt),false);
        b.sh.fk.types=2u<<14;
        check(lit,false); check(lit,true);
        ++g_state_generation; c.lt[7][6][3]+=1; check(lit,false);
        b.sh.fixed_transform=false; check(DrawConstantBytes(false),false);
        b.sh.fixed_transform=true; check(lit,false);
        ++b.upload_gen_; check(lit,false);
        g_reuse_constants=false; check(lit,false); g_reuse_constants=true;
    }
    puts("PASS shader ranges, sparse lights, active bytes, cache and slot transitions");
    b.core_.upload_cached=true; b.sh={};
    for(bool changing:{false,true}) {
        double t[2][5];
        for(unsigned r=0;r<5;++r) for(unsigned j=0;j<2;++j) {
            unsigned full=(j+r)&1;
            g_shader_hooks=full?&hooks:nullptr;
            ++g_state_generation;
            b.draw(c);
            auto bytes=b.upload_bytes_;
            auto start=std::chrono::steady_clock::now();
            for(int i=1;i<=50000;++i) {
                ++g_state_generation;
                if(changing) c.misc[0]=float(i);
                auto u=b.draw(c);
                asm volatile("" : : "r"(u.cpu) : "memory");
            }
            t[full][r]=std::chrono::duration<double,std::nano>(
                std::chrono::steady_clock::now()-start).count()/50000;
            assert(b.upload_bytes_-bytes==(changing?50000*(full?lit:unlit):0));
        }
        for(auto& a:t) std::sort(a,a+5);
        printf("change=%d full=%.1f limited=%.1f ns/draw\n",changing,t[1][2],t[0][2]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-gpu14-") as tmp:
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    exe = Path(tmp) / "test.exe"
    subprocess.run(["g++","-std=c++20","-O2","-Iwork/runtime","-x","c++","-",
                    "work/runtime/gpu/shaders.cpp","-o",str(exe)],
                   input=cpp.encode("ascii"),env=env,check=True)
    subprocess.run([exe],cwd=tmp,env=env,check=True,timeout=30)
