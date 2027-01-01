"""Exercise the prepared primary sphere against both prior and scalar gates."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import geometry13
import scene23 as p

root = Path("work/generated")
current = geometry13.body((root / "x86_recomp.17.cpp").read_text("ascii"))
prior = p.original(current)
assert prior != current == p.overlay(prior, str.replace) == p.overlay(current, str.replace)
legacy = p.overlay(prior, str.replace, legacy=True)
assert prior != legacy != current and p.overlay(legacy, str.replace) == current
unit = (root / "x86_recomp.17.cpp").read_text("ascii")
assert geometry13.overlay(unit.replace(current, legacy), str.replace) == unit
for bad in (prior + " ", current.replace(p.TAIL, ""), current.replace("frame + 52", "frame + 48"),
            current.replace("!ctx.top", "ctx.top", 1),
            current.replace("Pair20 a{st7,", "Pair20 a{st6,"),
            current.replace("regular25:", "changed25:")):
    try:
        p.overlay(bad, str.replace)
    except ValueError:
        continue
    raise AssertionError("Changed scene23 input accepted")
for name in ("sphere07.inc", "sphere20.inc"):
    assert (root / name).read_bytes() == Path("tools", name).read_bytes()
point = (root / "x86_recomp.92.cpp").read_text("ascii")
point = point[point.index("X86_FUNC(__imp__sub_0012628D)"):point.index("X86_WEAK_FUNC(sub_0012628D,")]
cpp = r"""
#include "cpu/x86_ops.h"
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <vector>
static unsigned hits, depths[8];
""" + point + Path("tools/point04.inc").read_text("ascii")
assert current.count("const unsigned top = ctx.top & 7;") == 1
counted = current.replace("float radius23;", "++hits; float radius23;").replace(
    "const unsigned top = ctx.top & 7;", "const unsigned top = ctx.top & 7; ++depths[top];")
cpp += "#define THPS_REFERENCE_SPHERE25\n" + current.replace("__imp__sub_0003C290", "before25")
cpp += "#undef THPS_REFERENCE_SPHERE25\n"
for name, text in (("before23", prior), ("after23", current),
                   ("scalar23", prior.replace('#include "sphere07.inc"', "")),
                   ("count23", counted)):
    cpp += text.replace("__imp__sub_0003C290", name)
cpp += r"""
constexpr uint32_t m=0x25bae8, world=0x2699e8, dist=0x2699f0, edge=1u<<26;
static uint32_t seed=157;
static uint32_t bits(){
    seed^=seed<<13; seed^=seed>>17; return seed^=seed<<5;
}
static void setup(uint8_t* base){
    for(unsigned j=0;j<16;++j) X86_MEMF32(m+4*j)=float(j%5==0);
    for(unsigned j=0;j<4;++j) X86_MEMF32(0x25bc54+4*j)=1;
    X86_MEMF32(0x25bb80)=1;
    X86_MEM32(world)=0;
}
static void verify(){
    std::vector<uint8_t> a(edge+4096),b(a.size()),c(a.size());
    for(unsigned n=0;n<32768;++n){
        auto* base=a.data();
        setup(base);
        X86Context x{},y{},z{};
        x.eax=bits();x.ebx=bits();x.ecx=bits();x.edx=bits();
        x.edi=bits();x.esi=bits();x.ebp=bits();
        x.cf=bits()&1;x.pf=bits()&1;x.zf=bits()&1;x.of=bits()&1;x.sf=bits()&1;
        x.top=n&16?n&7:0;x.fcw=n&32?895:127+256*((n>>9)&3);x.fsw=bits();
        for(auto& s:x.st)s=double(int32_t(bits()));
        x.esp=2048+(n&3);
        uint32_t mode=(n>>6)%16,src=64+(n&7);
        if(mode==1)x.esp=edge-16+bits()%72;
        if(mode==2)x.esp=m+bits()%96;
        if(mode==3)x.esp=dist-4+bits()%52;
        if(mode==4)x.esp=0x25bc54+bits()%60;
        if(mode==5)src=edge-1-bits()%16;
        if(mode==6)src=x.esp-44+bits()%48;
        if(mode==7)src=m;
        if(mode==8)X86_MEM32(world)=m;
        if(mode==9)X86_MEM32(0x25bc54+4*(n&3))=0x7fc00001;
        if(mode==10)X86_MEM32(0x25bb80)=0xff800000;
        if(mode==11)for(unsigned i=0;i<16;i++)X86_MEM32(m+4*i)=bits();
        if(mode==12)X86_MEM32(m)=0x7f7fffff;
        X86_MEM32(dist)=bits();
        for(unsigned i=0;i<3;i++)
            X86_MEMF32(src+4*i)=float(int(bits()%11)-5);
        if(mode==13)X86_MEM32(src+8)=0x80000000;
        if(mode==14)X86_MEM32(src)=0x7fc00400;
        X86_MEM32(x.esp+4)=src;
        X86_MEMF32(x.esp+8)=float(int(bits()%7)-2);
        if(mode==15)X86_MEM32(x.esp+8)=0x7fc00002;
        std::memcpy(&y,&x,sizeof(x));std::memcpy(&z,&x,sizeof(x));
        auto windows={0u,0x25ba00u,0x269800u,edge-256};
        for(auto off:windows){
            std::memcpy(b.data()+off,base+off,2304);
            std::memcpy(c.data()+off,base+off,2304);
        }
        before23(x,base);count23(y,b.data());scalar23(z,c.data());
        if (std::memcmp(&x,&y,sizeof(x)) || std::memcmp(&x,&z,sizeof(x))) {
            std::fprintf(stderr,"state mismatch case %u mode %u\n",n,mode);std::exit(71);
        }
        for(auto off:windows){
            assert(!std::memcmp(b.data()+off,base+off,2304));
            assert(!std::memcmp(c.data()+off,base+off,2304));
        }
    }
    assert(hits>4000);
    for(unsigned i=1; i<8; ++i)assert(depths[i]);
    assert(!depths[0]);
    std::printf("PASS 32768 scene23 CPU and memory triples, %u primary projections\n",hits);
}
int main(){
    verify();
    std::vector<uint8_t> data(0x270000);
    auto* base=data.data();
    setup(base);
    X86_MEM32(2052)=64; X86_MEMF32(2056)=2;
    for(unsigned top:{0u,1u,2u,3u,4u,5u,6u,7u}){
        double t[2][11],ratios[11];
        for(int r=0;r<11;r++){
            uint64_t sums[2]{};
            for(int j=0;j<2;j++){
                int side=(r+j)&1;
                X86Context ctx{};ctx.fcw=895;ctx.top=top;
                auto fn=side?after23:before25;
                auto start=std::chrono::steady_clock::now();
                constexpr int count=400000;
                for(int i=0;i<count;i++){
                    ctx.esp=2048;
                    X86_MEMF32(64)=float(((i*7)%13)-7);
                    X86_MEMF32(68)=float(((i*3)%17)-8);
                    X86_MEMF32(72)=float((i&7)-5);
                    fn(ctx,base);
                    sums[side]+=ctx.eax;
                }
                t[side][r]=std::chrono::duration<double,std::nano>(
                    std::chrono::steady_clock::now()-start).count()/count;
            }
            assert(sums[0] && sums[0]==sums[1]);
            ratios[r]=t[1][r]/t[0][r];
        }
        for(auto& row:t)std::sort(row,row+11);
        std::sort(ratios,ratios+11);
        std::printf("TOP %u ns/sphere 0.24 to 0.25 %.2f -> %.2f paired %.3f\n",top,t[0][5],t[1][5],ratios[5]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="scene23-") as tmp:
    exe = Path(tmp, "probe.exe")
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    subprocess.run(["g++", "-std=c++20", "-O3", "-fno-strict-aliasing", "-ffp-contract=off",
                    "-Iwork/runtime", "-Iwork/generated", "-x", "c++", "-", "-o", exe],
                   input=cpp.encode("ascii"), check=True, env=env)
    subprocess.run([exe], check=True, timeout=40, env=env)
