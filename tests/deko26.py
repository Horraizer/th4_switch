"""Differential tests for depth routing and all bytes of texel constants."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import deko26

def read(path):
    return Path("work/" + path).read_text("ascii")


def part(s, a, b):
    i = s.index(a)
    return s[i:s.index(b, i)]


new = read("switch/deko.cpp")
old = deko26.deko(new, str.replace, reverse=True)
assert old != new and deko26.deko(old, str.replace) == deko26.deko(new, str.replace) == new
h = read("switch/gfx_common.h")
tex = read("runtime/gpu/texture.cpp")
assert deko26.constants(h) in new
deko26.pinned(tex, "bool Describe(", "bool DescribeSurface(",
              "0e5faa63bd0c6135d8f1f269de9da036482c7c822b5d4eaadbb048879cfe7b7d")
deko26.pinned(read("runtime/cpu/x86_ops.h"), "struct alignas(64) ThpsBankDelta26 {", "\n}\n",
              "66d44b4012ab1fe36fe4e397875b0b9d84e47a9e0d308c2a3ce9dd6ebcd33d4d")
assert part(old, "uint32_t DekoBackend::BindGuestTexture(", "constexpr float kDepth24Max") == part(
    new, "uint32_t DekoBackend::BindGuestTexture(", "constexpr float kDepth24Max")
for bad in ("target_bits_.Add(key);", "DepthCopy(s)", "TexelExtent26(", "di == si"):
    try:
        deko26.deko(new.replace(bad, "changed"), str.replace)
    except ValueError:
        continue
    raise AssertionError(bad)


def route(s):
    draw = part(s, "void DekoBackend::Draw(", "    const bool profile =")
    return draw.split("DK_GATE();")[1].replace("return;", "return true;") + "return false;\n"


preamble = r"""
#include "gpu/shaders.h"
#include "gpu/texture.h"
#include "kernel/memory.h"
#include <cassert>
#include <cmath>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <unordered_map>
""" + part(read("runtime/cpu/x86_ops.h"), "struct alignas(64) ThpsBankDelta26 {", "\n}\n") + r"""
}
namespace kernel {
extern uint8_t* g_base;
""" + part(read("runtime/kernel/kernel.h"), "inline uint32_t R32(", "inline uint16_t R16(") + part(
    read("runtime/kernel/kernel.h"), "inline void* HostPtr(", "// ANSI_STRING") + r"""
}
extern unsigned descriptions;
namespace gpu {
"""
# Keep the decoder in a separate translation unit as in the production build.
decoder = preamble + part(tex, "const FormatInfo kUnknown", "uint32_t Log2(") + \
    part(tex, "const FormatInfo& Format(", "bool DescribeSurface(").replace(
        "using namespace kernel;", "using namespace kernel;\n#ifdef COUNT\n++descriptions;\n#endif") + r"""
}
namespace mem {
""" + part(read("runtime/kernel/memory.cpp"), "uint32_t VirtualFromPhysical(", "Stats Query()") + "}\n"

cpp = preamble + part(h, "float Bits(", "void Color(") + part(
    h, "template <class View, class Fmt>", "template <class Module>") + part(
    h, "uint64_t TargetMapKey(", "\n") + "\n" + part(h, "constexpr float kGlowBoxTexels", "void MatMul(") + r"""
using DkImageFormat = unsigned;
""" + deko26.ALIAS + r"""
extern "C" void old_fill(const State& s, const DrawTextures& stages, DrawConstants& c) {
    FillTextureConstants(s, stages, c);
}
""" + deko26.constants(h) + r"""
extern "C" void new_fill(const State& s, const DrawTextures& stages, DrawConstants& c) {
    FillTextureConstants(s, stages, c);
}
struct Model {
    using Target = unsigned;
    std::unordered_map<uint64_t, Target> targets_;
""" + part(new, "    struct TargetBits {", "    std::unordered_map<uint64_t, Target>") + r"""
    void add(uint32_t addr, bool depth) {
        auto key=TargetMapKey(addr,depth);
        Target t=addr;
""" + part(new, "    Target& ref = targets_[key];", "    // a new target starts cleared") + r"""
    }
    void reset(){
""" + part(new, "    targets_.clear();", "    draw_rt_ = draw_ds_ = nullptr;") + r"""
    }
    bool ready=true;
    unsigned from=0,to=0;
    [[gnu::noinline]]
""" + part(new,"bool DekoBackend::DepthCopy(", "    uint64_t hv, hp;").replace("DekoBackend::","") + r"""
        from=src;to=dst;
        return ready;
    }
    bool before(const State& s) {
""" + route(old) + r"""
    }
    bool after(const State& s) {
""" + route(new) + r"""
    }
};
extern "C" bool old_route(Model& m, const State& s){return m.before(s);}
extern "C" bool new_route(Model& m, const State& s){return m.after(s);}
}
"""
main = r"""
#define WIN32_LEAN_AND_MEAN
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
namespace kernel { uint8_t* g_base; }
using namespace gpu;
using kernel::W32;
unsigned descriptions=0;
void header(unsigned a,unsigned data,unsigned fmt=0x8810c21,unsigned size=0,unsigned type=0x40000){
    W32(a,type); W32(a+4,data); W32(a+8,0); W32(a+12,fmt); W32(a+16,size);
}
static State s;
static DrawTextures stages;
static Model m;
static DrawConstants x,y;
bool check(){
    std::memset(&x,0x3b,sizeof(x)); y=x;
    old_fill(s,stages,x); new_fill(s,stages,y);
    assert(!std::memcmp(&x,&y,sizeof(x)));
    m.from=m.to=0;
    bool result=old_route(m,s);
    auto a=m.from,b=m.to;
    m.from=m.to=0;
    assert(result==new_route(m,s) && m.from==a && m.to==b);
    return result;
}
template<bool opt>
double bench(unsigned count,bool fill){
    for(unsigned i=0;i<4;++i)s.textures[i]=i<count?0x10010+i*32:0;
    constexpr unsigned N=250000;
    auto start=std::chrono::steady_clock::now();
    for(unsigned i=0;i<N;++i){
        s.textures[0]=0x10110+(i%64)*32;
        bool r=opt?new_route(m,s):old_route(m,s);
        if(fill){
            if(opt)new_fill(s,stages,x);else old_fill(s,stages,x);
        }
        asm volatile("" : : "r"(r),"m"(x) : "memory");
    }
    return std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-start).count()/N;
}
int main(){
    using namespace kernel;
    g_base=static_cast<uint8_t*>(VirtualAlloc(nullptr,1ull<<32,MEM_RESERVE,PAGE_NOACCESS));
    assert(g_base);
    for (unsigned a:{0x10000u,0x80000000u,0x83ff0000u,0x0c000000u})
        assert(VirtualAlloc(g_base+a,65536,MEM_COMMIT,PAGE_READWRITE));
    const unsigned h=0x10010,src=0x80100000,dst=0x80200000;
    s.rt={1,0x200000};s.textures[0]=h;
    header(h,0x100000);
    m.add(src,true);m.add(dst,false);
    assert(!check());
    descriptions=0;
    new_route(m,s);new_fill(s,stages,x);
    assert(!descriptions);
    old_route(m,s);old_fill(s,stages,x);
#ifdef COUNT
    assert(descriptions==2);
#endif
    unsigned alias=0x80700000;
    auto slot=[](unsigned addr){return Model::TargetBits::Index(TargetMapKey(addr,true));};
    while(slot(alias)!=slot(dst))alias+=4;
    m.add(alias,true);assert(!check());
    m.add(dst,true);assert(check());
    m.ready=false;assert(!check());m.ready=true;
    s.rt.data=dst;header(h,src);assert(check());
    s.rt.data=src;assert(!check());s.rt.data=dst;
    s.rt.header=0;assert(!check());s.rt.header=1;
    s.textures[0]=0;assert(!check());s.textures[0]=h;
    for(auto fmt:{0x12e21u,0x10025u,0x10010031u}){
        header(h,src,fmt);assert(!check());
    }
    header(h,src,0x10010031,0x20001111);assert(check());
    m.targets_.erase(TargetMapKey(dst,true));assert(!check());
    m.add(dst,true);assert(check());
    m.reset();assert(!check());
    for(unsigned i=0;i<2048;++i)m.add(0x81000000+i*4096,true);
    m.add(dst,true);m.add(src,true);
    s.textures[0]=0x0bfffff4u;
    header(s.textures[0],src); assert(check());
    W32(s.textures[0]+4,dst); assert(!check());
    W32(s.textures[0]+16,0x271df27f); check();
    assert(y.texsize[0][0]==640 && y.texsize[0][1]==480);
    for(unsigned i=0;i<8192;++i){
        unsigned j=i%4, a=j==0?0x0bfffff4u:j==1?0xf0000021u:h+32*j;
        s.textures[j]=(i%47)?a:0;
        unsigned fmt=i*2654435761u;
        header(a,i%7?src:dst,fmt,i%3?0:~fmt,(i%31==0)?0x70000:(i&4)?0x50000:0x40000);
        stages.rt[j]=(i&8)!=0;stages.k[j]=1.5f;
        stages.wide[j]=(i&16)?2.f:0;stages.blur[j]=(i&32)!=0;
        for(unsigned k=kTssBumpEnvMat00;k<=kTssBumpEnvLOffset;++k)s.tss[j][k]=fmt+k;
        check();
    }
    puts("PASS depth pair, physical and virtual aliases, collision, retirement, reset, live headers, blur and bump bytes");
#ifndef COUNT
    m.reset();m.add(src,true);m.add(dst,false);
    stages={};
    for(unsigned i=0;i<80;++i)header(h+i*32,0x81000000+i*4096);
    for(unsigned i=0;i<64;++i){TextureDesc d;assert(Describe(0x10110+i*32,d) && d.width==256 && d.height==256);}
    for(unsigned count:{0,1,2,4}){
        double a[7],b[7];
        for(int j=0;j<7;++j){
            if(j&1)b[j]=bench<true>(count,count!=0);
            a[j]=bench<false>(count,count!=0);
            if(!(j&1))b[j]=bench<true>(count,count!=0);
        }
        std::sort(a,a+7);std::sort(b,b+7);
        printf("host ns/draw route + %u constant stages: %.2f -> %.2f\n",count,a[3],b[3]);
    }
#endif
    assert(VirtualFree(g_base,0,MEM_RELEASE));
}
"""
flags = ["-std=c++20", "-O2", "-fno-strict-aliasing", "-ffp-contract=off", "-Iwork/runtime"]
# Optional assembly listing for the two isolated routes. Supply a compiler
# path after --a64. Keep old and new separate for inlining decisions.
if "--a64" in sys.argv:
    cc = sys.argv[sys.argv.index("--a64") + 1]
    before = cpp.replace(deko26.constants(h), "")
    before = before.replace(part(before, 'extern "C" void new_fill', "struct Model {"), "")
    before = before.replace(part(before, "    bool after(", "};\nextern"), "")
    before = before.replace(part(before, 'extern "C" bool new_route', "\n"), "")
    after = cpp.replace(part(cpp, 'extern "C" void old_fill', "static bool TexelExtent26("), "")
    after = after.replace(part(after, "    bool before(", "    bool after("), "")
    after = after.replace(part(after, 'extern "C" bool old_route', "\n"), "")
    for src in (decoder, before, after):
        subprocess.run([cc, *flags, "-mcpu=cortex-a57", "-S", "-x", "c++", "-", "-o", "-"],
                       input=src.encode("ascii"), check=True)
    sys.exit(0)
with tempfile.TemporaryDirectory(prefix="th4-deko26-") as tmp:
    obj = Path(tmp)/"decode.o"
    exe = Path(tmp)/"probe.exe"
    for mode in (["-DCOUNT"], []):
        cmd = ["g++", *flags, *mode]
        subprocess.run(cmd+["-c", "-x", "c++", "-", "-o", obj], input=decoder.encode("ascii"), check=True)
        subprocess.run(cmd+["-x", "c++", "-", "-x", "none", obj, "-o", exe],
                       input=(cpp+main).encode("ascii"), check=True)
        subprocess.run([exe], check=True, timeout=15)
