"""Run the actual DrawVerticesUP entry with a recording backend."""
from pathlib import Path
import os
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
rt = Path("work/runtime/xdk/d3d8.cpp").read_text("ascii")
test = Path("work/test/d3d8.cpp").read_text("ascii")
unit = Path("work/generated/x86_recomp.9.cpp").read_text("ascii")
assert unit.count("X86_PUSH32(0x29DB5u); sub_00114050(ctx, base);") == 1
start = rt.index("HLE_STDCALL(D3DDevice_DrawVerticesUP,")
entry = rt[start:rt.index("\n}", start)+2]
assert test.count(entry) == 1
header = '#include "gpu/movie18.h"'
assert header in rt and header in test
assert Path("work/runtime/gpu/movie18.h").read_bytes() == Path("tools/movie18.h").read_bytes()

cpp = r"""
#include "xdk/hle.h"
#include <array>
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdio>
""" + header + r"""
namespace kernel { uint8_t* g_base; }
using namespace kernel;
namespace app { bool wide; bool Widescreen() {return wide;} }
static std::recursive_mutex g_lock;
static constexpr unsigned kDevPush=12;
static unsigned g_walk, cursor, calls, walks;
static struct {unsigned vs_handle;} g_state;
static unsigned Dev(unsigned){return cursor;}
static void Walk(unsigned end){g_walk=end; ++walks;}
struct Vertex { float x,y,z,w; unsigned color; float u,v; };
using Strip=std::array<Vertex,4>;
static_assert(sizeof(Strip)==112);
static Strip observed;
static bool changed;
static unsigned expected_prim, expected_count, expected_stride;
static void DrawUp(unsigned p,unsigned n,const void* src,unsigned stride){
    ++calls;
    assert(p==expected_prim && n==expected_count && stride==expected_stride);
    changed=src!=HostPtr(0x401);
    std::memcpy(observed.data(),src,sizeof(observed));
}
""" + entry + r"""
int main(){
    uint8_t memory[4096]{};
    g_base=memory;
    unsigned total=0;
    for(unsigned height:{480u,448u})for(bool wide:{true,false})for(unsigned bad=0;bad<13;++bad){
        Strip source{};
        for(unsigned k=0;k<4;k++){
            float x=(k&1)?640.f:0.f, y=(k&2)?480.f:0.f;
            source[k]={x,y,0,0,0xff808080u+k,x-.5f,(k&2)?height-.5f:-.5f};
        }
        if(bad==6) source[3].x=603;
        if(bad==7) source[0].u=0;
        if(bad==8) source[2].v=439.5f;
        if(bad==9) source[3].v=1;
        if(bad==10) source[0].y=4;
        if(bad==11) source[1].u=382.5f;
        if(bad==12) source[0].x=std::nanf("");
        X86Context ctx{}; ctx.esp=128;
        app::wide=wide; g_state.vs_handle=bad==5?0x142:0x144;
        expected_prim=bad==2?5:6; expected_count=bad==3?3:4; expected_stride=bad==4?24:28;
        W32(128,bad==1?0x29db6:0x29db5); W32(132,expected_prim); W32(136,expected_count);
        W32(140,0x401); W32(144,expected_stride);
        std::memcpy(HostPtr(0x401),source.data(),sizeof(source));
        g_walk=cursor=20; if(wide) cursor+=4;
        calls=walks=0;
        GUEST(D3DDevice_DrawVerticesUP)(ctx,g_base);
        assert(ctx.esp==148 && ctx.eax==0 && calls==1 && walks==unsigned(wide) && g_walk==cursor);
        assert(!std::memcmp(HostPtr(0x401),source.data(),sizeof(source)));
        if(bad || (!wide && height==480)){
            assert(!changed && !std::memcmp(&observed,&source,sizeof(source)));
        }else{
            for(unsigned pixels:{720u,1080u}){
                float width=pixels*(wide?16.f/9:4.f/3);
                float scale=std::min(width/640.f,pixels/float(height));
                for(unsigned k=0;k<4;k++){
                    const auto& v=observed[k];
                    if(height==480) assert(v.x==((k&1)?560.f:80.f));
                    float x=width/2+((k&1)?320.f:-320.f)*scale;
                    float y=pixels/2+((k&2)?.5f:-.5f)*height*scale;
                    assert(std::fabs(v.x*width/640-x)<.001f && std::fabs(v.y*pixels/480-y)<.001f);
                    assert(!std::memcmp(&v.z,&source[k].z,20));
                }
            }
        }
        ++total;
    }
    std::printf("PASS %u movie and fallback cases, 720p/1080p, 4:3/16:9, 448/480, UVs and guest memory\n",total);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-film18-") as tmp:
    exe = Path(tmp) / "movie.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-Iwork/generated",
                    "-x", "c++", "-", "-o", exe], input=cpp.encode("ascii"), check=True)
    subprocess.run([exe], check=True, timeout=30)
