"""Compare the packed 376F0 entry against its existing geometry12 loop."""
from pathlib import Path
import os, subprocess, sys, tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import geometry12 as g
import material23 as m
import pack21

name = "x86_recomp.14.cpp"
unit = (Path("work/generated") / name).read_text("ascii")
packed = (Path("work/packed21") / name).read_text("ascii")
assert pack21.pack(unit) == packed
assert g.overlay(unit, str.replace) == unit
new = g.body(packed, "376F0")
assert new.count(m.FAST) == 1
old = new.replace(m.FAST, "")
block = old.split(g.MID)[1].split(g.END)[0]
assert old.replace(block, m.local(block)) == new
try:
    m.local(block.replace("g_edi", "g_esi", 1))
except ValueError:
    pass
else:
    raise AssertionError("accepted a changed local loop")

cpp = r"""
#include "stack10.h"
#include <windows.h>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstring>
static uint32_t dest;
static bool trace=true;
static X86Context seen;
static uint32_t args[4],calls;
X86_FUNC(sub_001180E0) {
    if(trace){
        ++calls;
        std::memcpy(&seen,&ctx,sizeof(ctx));
        for(unsigned i=0;i<4;i++)args[i]=X86_MEM32(ctx.esp+4*i);
        assert(args[0]==0x3770e && !args[2]);
    }
    ctx.esp+=12;
    ctx.eax=dest;
}
""" + old.replace("__imp__sub_000376F0","prior") + new.replace("__imp__sub_000376F0","current") + r"""
constexpr unsigned pages[]={0,0x7fff0000,0x80000000,0x07ff0000,0x08000000,0x83ff0000,0x84000000,0xffff0000};
constexpr unsigned size=65536;
uint8_t* space(){
    auto* p=static_cast<uint8_t*>(VirtualAlloc(nullptr,1ull<<32,MEM_RESERVE,PAGE_NOACCESS));
    assert(p);
    for(unsigned off:pages)assert(VirtualAlloc(p+off,size,MEM_COMMIT,PAGE_READWRITE));
    return p;
}
void setup(uint8_t* base,unsigned obj,unsigned table,unsigned src,unsigned n,unsigned step){
    X86_MEM8(obj)=3;
    X86_MEM16(obj+6)=step;
    X86_MEM16(obj+8)=n;
    X86_MEM16(obj+14)=1;
    X86_MEM32(obj+40)=0x2000;
    X86_MEM32(obj+56)=0x55443322;
    X86_MEM32(obj+132)=src;
    X86_MEM32(0x20d8)=table;
    for(unsigned i=0;i<256;i++)X86_MEM32(table-516+4*i)=0xa1000000u+i;
    if(src)for(unsigned i=0;i<n;i++)X86_MEM8(src+i)=uint8_t(i*79+1);
}
int main(){
    uint8_t *a=space(),*b=space();
    unsigned comparisons=0;
    auto check=[&](unsigned obj,unsigned out){
        for(unsigned off:pages)std::memcpy(b+off,a+off,size);
        dest=out-3;
        X86Context c{},d{},saved{};
        c.esp=0xe000;c.ecx=obj;c.edi=42;c.esi=17;c.cf=c.of=1;c.top=6;c.st[6]=3.5;
        std::memcpy(&d,&c,sizeof(c));
        calls=0;prior(c,a);
        auto count=calls;
        std::memcpy(&saved,&seen,sizeof(saved));
        uint32_t words[4];std::memcpy(words,args,sizeof(args));
        calls=0;current(d,b);
        assert(count==calls && !std::memcmp(&saved,&seen,sizeof(seen)));
        assert(!std::memcmp(words,args,sizeof(args)) && !std::memcmp(&c,&d,sizeof(c)));
        for(unsigned off:pages)assert(!std::memcmp(a+off,b+off,size));
        ++comparisons;
    };
    for(unsigned i=0;i<300;i++){
        unsigned obj=i%2?0x3800u:0xf0003800u;
        unsigned table[]={0x5000,0x08005001,0xf0005000,0x07fffffc,0x08000204,0x80000203,0x83fffe04};
        unsigned src[]={0x6011,0xf0006000,0x07fffff0,0xfffffff0,0x83fffff0};
        unsigned out[]={0x8000,0x80008000,0x07ffffc0,0xffffffc0,0x83ffffc0,0x6005,0x5000};
        setup(a,obj,table[i%7],src[i%5],i%3?256:i/3,i%4?24:0);
        check(obj,out[(i/5)%7]);
    }
    // First colour write changes the next stride, count, index address or byte.
    for(unsigned offset:{6,8,132,0x5001}){
        uint8_t* base=a;
        setup(base,0x08001000,0x5000,0x08006000,16,12);
        X86_MEM32(0x5000)=offset==6?0x00100004:offset==8?2:offset==132?0x6000:0x17161514;
        check(0x08001000,0xf0001000+offset);
    }
    for(unsigned src:{0,0x6000}){
        setup(a,0x1000,0x5000,src,0,1);check(0x1000,0x8000);
    }
    printf("PASS %u full comparisons including call, stack, aliases, bank crossings and mutations\n",comparisons);
    trace=false;dest=0x8000;
    for(unsigned n:{0,1,4,16,64,128,256}){
        setup(a,0x1000,0x5000,0x6000,n,24);
        double times[2][7];
        for(int i=0;i<7;i++)for(int k=0;k<2;k++){
            int mode=k^(i&1);
            auto fn=mode?current:prior;
            X86Context c{};
            unsigned reps=50000;
            auto start=std::chrono::steady_clock::now();
            for(unsigned j=0;j<reps;j++){
                c.ecx=0x1000;c.esp=0xe000;
                fn(c,a);
            }
            times[mode][i]=std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-start).count()/reps;
            assert(c.eax==n && c.esp==0xe004);
        }
        for(auto& row:times)std::sort(row,row+7);
        printf("%u vertices ns/call %.2f -> %.2f\n",n,times[0][3],times[1][3]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-material23-") as tmp:
    env = dict(os.environ,TMP=tmp,TEMP=tmp,TMPDIR=tmp)
    exe = Path(tmp)/"draw.exe"
    subprocess.run(["g++","-std=c++20","-O2","-ffp-contract=off","-fno-strict-aliasing","-fsigned-char",
                    "-Iwork/runtime","-Iwork/generated","-x","c++","-","-o",exe],
                   input=cpp.encode("ascii"),env=env,check=True)
    subprocess.run([exe],cwd=tmp,env=env,check=True,timeout=30)
