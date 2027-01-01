"""Compare both unit 16 shader binds at entry, each external call and return."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import bind12
import geometry14
import pack21
import shader22 as s
import stack10

unit = Path("work/generated/x86_recomp.16.cpp").read_text("ascii")
raw = s.overlay(unit, restore=True)
patched = s.overlay(unit)
assert raw != patched and s.overlay(raw) == s.overlay(patched) == patched
assert s.overlay(patched, restore=True) == raw
assert stack10.overlay(16, patched) == bind12.overlay(patched, str.replace) == patched
assert geometry14.overlay(patched, str.replace) == patched
old = pack21.pack(raw)
new = pack21.pack(patched)
assert s.overlay(new, restore=True) == old
for bad in (raw.replace("// 0003B5D7 ", "// missing ", 1),
            raw.replace("// 0003B62F ", "// missing ", 1),
            patched.replace("goto bind22_c;", "return;", 1),
            patched.replace("bind22_constants:\n", "", 1),
            patched + s.body(raw, "F0")):
    assert bad not in (raw, patched)
    try:
        s.overlay(bad)
    except ValueError:
        continue
    raise AssertionError("Unexpected bind code accepted")


def entries(text, tag):
    return "\n".join(s.body(text, k).replace("sub_0003B5", tag) for k in ("C0", "F0"))


cpp = r"""
#include "stack10.h"
#include <windows.h>
#include <cassert>
#include <cstdio>
#include <vector>
#include <algorithm>
#include <chrono>
using B = uint8_t;
using U = uint32_t;
static U start, mode, seen;
constexpr U alt = 0x08000008u;
static std::vector<B> log22;
static B* bank(){
    auto p = (B*)VirtualAlloc(nullptr, (1ull<<32)+4096, MEM_RESERVE, PAGE_NOACCESS);
    assert(p);
    return p;
}
static B *a=bank(), *b=bank();
static void map(B* base, U sp){
    for(int i=-40;i<24;i+=4)
        assert(VirtualAlloc(base+thps_va(sp+i),4,MEM_COMMIT,PAGE_READWRITE));
}
static void snap(X86Context& c,B* base,U event){
    auto save=[](const void* p,size_t size){
        auto f=(const B*)p;
        log22.insert(log22.end(),f,f+size);
    };
    save(&event,4);save(&c,sizeof c);
    save(base+0x25bc80,192);
    for(U sp:{start,alt})for(int i=-40;i<24;i+=4)save(base+thps_va(sp+i),4);
}
[[gnu::noinline]] static void hook(X86Context& c,B* base,U event,U pop){
    seen |= event;
    snap(c,base,event);
    c.esp+=pop;
    c.eax=event+123;
    c.cf^=1;
    if(mode){
        if(mode==2)c.esp=alt;
        c.esi=0xf0234567;
        c.ebx=0x123;
        X86_MEM32(c.esp)=0xabc00000+event;
        X86_MEM32(c.esp+4)=0x98760000+event;
        X86_MEM8(0x25bd08)=(mode==3 ? 0x23 : 0x77);
    }
}
X86_FUNC(sub_00117F80){hook(ctx,base,1,8);}
X86_FUNC(sub_00119140){hook(ctx,base,2,8);}
X86_FUNC(sub_00119340){hook(ctx,base,4,16);}
""" + entries(old, "prior") + "\n" + entries(new, "current") + r"""
static X86Func* impl[2][2]={{__imp__priorC0,__imp__priorF0},
                            {__imp__currentC0,__imp__currentF0}};
static U count;
static void check(U id,U mask,U arg){
    X86Context c;
    std::vector<B> before;
    for(U side=0;side<2;side++){
        B* base=side?b:a;
        std::memset(&c,0,sizeof c);
        c.esp=start;c.esi=0x43210123;c.ebx=0x89abcdef;
        c.cf=c.pf=c.sf=1;c.ecx=0x12345678;
        std::memset(base+0x25bc80,0x53,192);
        for(U sp:{start,alt})for(int i=-40;i<24;i+=4)X86_MEM32(sp+i)=0xdead0000+i;
        X86_MEM32(start+4)=arg;
        X86_MEM32(id?0x25bcc0:0x25bd0c)=(mask&1)?0x8000u:0;
        X86_MEM32(id?0x25bcc4:0x25bcbc)=arg^(mask&2);
        X86_MEM8(0x25bd08)=mask&4;
        log22.clear();
        impl[side][id](c,base);
        snap(c,base,0);
        if(!side)before=log22;
        else assert(before==log22);
    }
    count++;
}
// The argument is inaccessible. A disabled bind must not read it.
static void disabled(U id){
    constexpr U sp=0xd1000ffcu;
    B* base=a;
    assert(VirtualAlloc(base+sp-8,12,MEM_COMMIT,PAGE_READWRITE));
    X86_MEM32(id?0x25bcc0:0x25bd0c)=17;
    for(auto& pair:impl){
        X86Context c{};
        c.esp=sp;c.esi=1;c.ebx=2;
        X86_MEM32(sp-8)=3;X86_MEM32(sp-4)=4;
        X86_MEM8(0x25bd08)=5;
        pair[id](c,base);
        assert(c.esp==sp+4 && c.eax==17 && c.esi==1 && c.ebx==2);
        assert(X86_MEM32(sp-8)==(id?1u:3u) && X86_MEM32(sp-4)==(id?2u:4u));
        assert(X86_MEM8(0x25bd08)==(id?0:5));
    }
}
static void bench(U id){
    B* base=a;
    constexpr U sp=0xd0002000, n=1000000;
    map(base,sp);
    X86_MEM32(sp+4)=99;
    X86_MEM32(id?0x25bcc0:0x25bd0c)=0;
    X86_MEM32(id?0x25bcc4:0x25bcbc)=99;
    X86_MEM8(0x25bd08)=0;
    double ns[2][9];
    for(U r=0;r<9;r++)for(U k=0;k<2;k++){
        U side=k^(r&1);
        auto fn=impl[side][id];
        X86Context c{};
        c.esi=87;c.ebx=61;
        auto begin=std::chrono::steady_clock::now();
        for(U i=0;i<n;i++){c.esp=sp;fn(c,base);}
        ns[side][r]=std::chrono::duration<double,std::nano>(
            std::chrono::steady_clock::now()-begin).count()/n;
        assert(c.eax==(id?0u:99u) && c.esp==sp+4 && X86_MEM32(sp-4)==(id?61u:87u));
    }
    for(auto& row:ns)std::sort(row,row+9);
    printf("%s median hit prior %.2f current %.2f ns\n",id?"F0":"C0",ns[0][4],ns[1][4]);
}
int main(int argc,char**){
    for(B* base:{a,b}){
        map(base,alt);
        assert(VirtualAlloc(base+0x25bc80,192,MEM_COMMIT,PAGE_READWRITE));
    }
    for(U edge:{0u,0x08000000u,0x0c000000u,0xf0000000u,0xf4000000u,0x80000000u,
                0xd0000000u,0xd0010000u,0xe0000000u,0x25bcbcu,0x25bcc4u,0x25bd08u}){
        for(int offset:{-4,-1,0,1,3,4,6,8,12,16,20,24}){
            start=edge+offset;
            map(a,start);map(b,start);
            for(U id=0;id<2;id++)for(U mask=0;mask<8;mask++)
                for(U arg:{0u,0x80000000u,0xffffffffu})
                    for(mode=0;mode<4;mode++)check(id,mask,arg);
        }
    }
    assert(seen==7);
    disabled(0);disabled(1);
    printf("PASS %u shader bind context, callback, stack and global comparisons\n",count);
    if(argc==1){bench(0);bench(1);}
}
"""
with tempfile.TemporaryDirectory(prefix="th4-shader22-") as tmp:
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    exe = Path(tmp, "shader22.exe")
    for flags in ([], ["-DTHPS_REFERENCE_STACK"], ["-DTHPS_REFERENCE_SHADER22"]):
        subprocess.run(["g++", "-std=c++20", "-O2", "-fno-strict-aliasing", "-pipe",
                        "-Iwork/generated", "-Iwork/runtime", *flags, "-x", "c++", "-", "-o", exe],
                       input=cpp.encode("ascii"), env=env, check=True)
        out = subprocess.check_output([exe, *flags], env=env, timeout=30, text=True)
        assert out.startswith("PASS 27648 ")
        print(out, end="")
