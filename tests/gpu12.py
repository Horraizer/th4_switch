"""Trace generated binding decisions and benchmark the 24-byte vertex layout."""
from pathlib import Path
import os, re, subprocess, tempfile

os.chdir(Path(__file__).resolve().parents[1])
s = Path("work/switch/deko.cpp").read_text("ascii")


def part(a, b):
    i = s.index(a)
    return s[i:s.index(b, i)]


vf = part("void VertexFormat(", "DkPrimitive Primitive(")
enums = sorted(set(re.findall(r"DkVtxAttrib(?:Size|Type)_\w+", vf)))
bind = part("    const bool reuse = bindings_.Reuse(", "    phase(kPhPipeline)")
assert bind.count("inputs_.Reuse(") == 1 and "if (!reuse) BindState(s, a, sh);" in s
assert s.count("    dynamic_.Reset();\n    bindings_.Reset();") == 8
cpp = r"""
#include "gpu/vertex.h"
#include "render_cache.h"
#include <dxgiformat.h>
#include <chrono>
#include <cstdio>
#include <cassert>
#include <algorithm>
using namespace gpu;
using DkGpuAddr = uint64_t;
using DkResHandle = unsigned;
using DkShader = int;
enum DkStage { DkStage_Vertex, DkStage_Fragment };
enum { kUboRange=3072, DkStageFlag_GraphicsMask=3 };
struct DkVtxAttribState {
    unsigned bufferId:5,offset:12,isBgra:1,isFixed:1,size:6,type:6,pad:1;
};
struct DkVtxBufferState { unsigned stride, divisor; };
enum { """ + ",".join(enums) + " };\n" + vf + r"""
struct Trace {
""" + part("    DkVtxAttribState input_attrs_", "    void ClearTarget(") + part(
    "    thps::DrawBindings<Assembled> bindings_;", "    uint64_t pipeline_hits_") + r"""
    struct Result {
        const int *vs{}, *ps{};
        uint64_t u[2][2]{}, address[16]{};
        unsigned tex[4]{}, bytes[16]{}, count{}, buffers{};
        DkVtxAttribState attr[16]{};
        DkVtxBufferState vb[16]{};
    } out{};
    unsigned shaders=0, layouts=0, uniforms=0, textures=0, streams=0;
    void dkCmdBufBindShaders(int,int,const int** p,int) {
        out.vs=p[0]; out.ps=p[1]; ++shaders;
    }
    void dkCmdBufBindUniformBuffer(int,DkStage st,int i,uint64_t addr,int) {
        out.u[st][i]=addr; ++uniforms;
    }
    void dkCmdBufBindTextures(int,DkStage,int,const unsigned* p,int) {
        std::memcpy(out.tex,p,sizeof(out.tex)); ++textures;
    }
    void dkCmdBufBindVtxAttribState(int,const DkVtxAttribState* p,unsigned n) {
        out.count=n; std::memcpy(out.attr,p,n*sizeof(*p)); ++layouts;
    }
    void dkCmdBufBindVtxBufferState(int,const DkVtxBufferState* p,unsigned n) {
        out.buffers=n; std::memcpy(out.vb,p,n*sizeof(*p));
    }
    void dkCmdBufBindVtxBuffer(int,unsigned i,uint64_t addr,unsigned n) {
        out.address[i]=addr; out.bytes[i]=n; ++streams;
    }
    template<bool fast>
    bool draw(uint64_t pgen, const State& s, const Assembled& a, unsigned id, unsigned ps) {
        int cmd=0;
        struct {const int *vs,*ps;} sh{&modules[s.vs_handle==0x142?0:1], &modules[ps]};
        struct {uint64_t gpu;} vc{1},dc{2+(id>>2)};
        std::array<unsigned,4> tex{1,2,id%7,4};
        uint64_t vbuf[2]{0x100000000ull+id,9};
""" + bind.replace("inputs_.Reuse(", "fast && inputs_.Reuse(") + r"""
        if (!reuse) {
""" + part("    auto& attribs = input_attrs_;", "    DkRasterizerState rs;") + r"""
        }
""" + part("    dynamic_.valid = true;", "    DkPrimitive prim_dk") + r"""
        asm volatile("" : : "r"(&out) : "memory");
        return reuse;
    }
    inline static int modules[3]{};
};
Assembled geometry(){
    Assembled a;
    a.regs=0x209;
    a.elements[0]={DXGI_FORMAT_R32G32B32_FLOAT,0,0};
    a.elements[3]={DXGI_FORMAT_B8G8R8A8_UNORM,0,12};
    a.elements[9]={DXGI_FORMAT_R32G32_FLOAT,0,16};
    a.buffer_count=1;
    a.buffers[0]={nullptr,240,24};
    return a;
}
int main(){
    State s{};
    s.vs_handle=0x142;
    auto a=geometry();
    Trace ref,cur;
    unsigned i=0;
    auto check=[&](bool rebind, unsigned ps=1, bool known=true){
        ++i;
        auto before=cur.shaders;
        s.rs[kRsCullMode]=(i&1)?0x900:0;
        uint64_t gen=known?i:0;
        bool x=ref.draw<false>(gen,s,a,i,ps);
        bool y=cur.draw<true>(gen,s,a,i,ps);
        assert(!x && !y && cur.shaders==before+rebind && cur.layouts==cur.shaders);
        assert(!std::memcmp(&ref.out,&cur.out,sizeof(cur.out)));
    };
    for(int j=0;j<1024;++j) check(!j);
    assert(ref.layouts==1024 && cur.layouts==1 && cur.streams==1024);
    assert(cur.textures==1024 && cur.uniforms==516);
    check(true,2); check(false,2); check(true);
    s.vs_handle=0x144; check(true); check(false);
    s.vs_handle=0x142; check(true);
    ref.dynamic_.Reset(); cur.dynamic_.Reset();
    check(true); check(false);
    ref.dynamic_.Reset(); cur.dynamic_.Reset();
    ref.bindings_.Reset(); cur.bindings_.Reset();
    check(true); check(false);
    check(true,1,false); check(true,1,false); check(true);
    a.topology=Topology::Lines; check(true);
    a.buffers[0].stride=28; check(true);
    a.elements[9].offset=20; check(true);
    a.elements[9].format=DXGI_FORMAT_R32_FLOAT; check(true);
    a.regs=9; check(true);
    a.buffer_count=2; a.buffers[1]={nullptr,40,4}; check(true);
    a.elements[3].buffer=1; check(true); check(false);
    a.buffers[1].stride=8; check(true);
    for(unsigned j=0;j<1024;++j) {
        if(j%31==0) {ref.dynamic_.Reset();cur.dynamic_.Reset();}
        if(j%89==0) {
            ref.dynamic_.Reset(); cur.dynamic_.Reset();
            ref.bindings_.Reset(); cur.bindings_.Reset();
        }
        s.simple[kMZWriteEnable>>2]=(j/6)&1;
        a.buffers[1].stride=(j/10)&1?4:8;
        ++i;
        bool x=ref.draw<false>(i,s,a,i+1,1+(j/15)%2);
        bool y=cur.draw<true>(i,s,a,i+1,1+(j/15)%2);
        assert(x==y && !std::memcmp(&ref.out,&cur.out,sizeof(cur.out)));
    }
    puts("PASS changing cull: layouts 1024 -> 1, streams 1024, resource and reset equivalence");
    for(unsigned mode=0;mode<3;++mode) for(bool fast:{false,true}){
        Trace t;
        auto g=geometry();
        auto start=std::chrono::steady_clock::now();
        for(unsigned j=1;j<=200000;++j){
            s.rs[kRsCullMode]=mode==1 && (j&1)?0x900:0;
            unsigned ps=mode==2?1+(j&1):1;
            if(fast) t.draw<true>(j,s,g,j,ps); else t.draw<false>(j,s,g,j,ps);
        }
        double ns=std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-start).count();
        printf("stable/cull/shader mode=%u fast=%d layouts=%u %.1f ns/draw\n",mode,fast,t.layouts,ns/200000);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-gpu12-") as tmp:
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    exe = Path(tmp) / "trace.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-Iwork/switch",
                    "-x", "c++", "-", "-o", str(exe)], input=cpp.encode("ascii"), env=env, check=True)
    subprocess.run([exe], cwd=tmp, env=env, check=True, timeout=15)
