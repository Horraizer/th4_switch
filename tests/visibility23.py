"""Exercise kernel-stack occluder calls and the unmodified translation."""
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import visibility23 as patch

g = runpy.run_path("tests/occlusion05.py")
unit = Path("work/generated/x86_recomp.16.cpp").read_text("ascii")
assert patch.overlay(unit) == unit
assert patch.helper(g["fast"]) == Path("work/generated/visibility23.inc").read_text("ascii")
for altered in (unit.replace(patch.HOOK, patch.HOOK*2), unit.replace(patch.ANCHOR, "// stale", 1)):
    try:
        patch.overlay(altered)
    except ValueError:
        continue
    raise AssertionError("Unexpected occlusion body")

src = g["source"].split("int main()")[0] + r"""
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
static uint8_t* reserve(){
    auto p=(uint8_t*)VirtualAlloc(nullptr,(1ull<<32)+4096,MEM_RESERVE,PAGE_NOACCESS);
    assert(p && VirtualAlloc(p,0x300000,MEM_COMMIT,PAGE_READWRITE));
    for(unsigned addr:{0x80000000u,0x84000000u,0xCfffffffu,0xd0008000u,0xe0000000u,0x08000000u})
        assert(VirtualAlloc(p+addr-128,256,MEM_COMMIT,PAGE_READWRITE));
    return p;
}
int main(){
    uint8_t* base=reserve(), *other=reserve();
    unsigned done=0;
    for(unsigned n:{0u,1u,4u,12u,64u,65u})
    for(unsigned pc=0;pc<4;pc++)
    for(unsigned top=0;top<8;top++)
    for(unsigned mode=0;mode<8;mode++)
    for(unsigned sp:{0xcffffffcu,0xd0000000u,0xd0008000u,0xdffffffcu})
    for(unsigned ptr:{64u,sp-20,sp-24,sp-26,sp-16,sp+4,0x08000030u,0x07fffffcu}){
        X86Context c{},d{};
        setup(c,base,n,mode,pc,top);
        c.esp=sp;
        std::memset(base+sp-64,0x35,128);
        for(unsigned i=0;i<12;i+=4) {
            X86_MEM32(ptr+i)=X86_MEM32(64+i);
            std::memcpy(other+thps_va(ptr+i),base+thps_va(ptr+i),4);
        }
        X86_MEM32(sp+4)=ptr;
        X86_MEM32(sp+8)=X86_MEM32(2056);
        X86_MEM32(sp+12)=X86_MEM32(2060);
        if(mode==5 && n) X86_MEM32(0x25bd98)=(sp-24-0x25bdf4)/4;
        std::memcpy(other,base,2200);
        std::memcpy(other+sp-64,base+sp-64,128);
        std::memcpy(other+0x25bd98,base+0x25bd98,6200);
        std::memcpy(other+0x2699e8,base+0x2699e8,4);
        std::memcpy(&d,&c,sizeof(c));
        baseline(c,base);
        __imp__sub_0003A350(d,other);
        assert(!std::memcmp(&c,&d,sizeof(c)));
        assert(!std::memcmp(base+sp-64,other+sp-64,128));
        assert(!std::memcmp(base+0x25bd98,other+0x25bd98,6200));
        ++done;
    }
    printf("PASS %u queries, D-stack, mirrors, split banks, precision, stack and counter aliases\n",done);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-visibility23-") as tmp:
    exe=Path(tmp)/"test.exe"
    subprocess.run(["g++","-std=c++20","-O2","-ffp-contract=off","-fno-strict-aliasing",
                    "-Iwork/runtime","-Iwork/generated","-x","c++","-","-o",exe],
                   input=src.encode("ascii"),check=True)
    subprocess.run([exe],cwd=tmp,check=True,timeout=45)
