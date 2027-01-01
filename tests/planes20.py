"""Differential against the generated guest and timing against the preceding loop."""
from pathlib import Path
import hashlib
import os
import runpy
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
g = runpy.run_path("tests/occlusion05.py")
current = g["fast"]
before = current[:current.index("    for (uint32_t i = 0;")] + r"""    for (uint32_t i = 0; i < ctx.ebx; ++i) {
        for (uint32_t j = 0; j < 5; ++j) {
            const uint32_t p = ctx.edi + 92*i + 16*j;
            float plane[4];
            std::memcpy(plane, table + 92*i + 16*j, sizeof(plane));
            const double yy = y * plane[1];
            const double zx = z * plane[2] + x * plane[0];
            const double d = (zx + yy) - plane[3];
            // Restart before committing any state on unusual plane data.
            if (!std::isfinite(d)) goto loc_0003A3A4;
            const bool inside = d < limit;
            if (inside && j < 4) continue;
            if (!inside && i+1 < ctx.ebx) break;

            X87_ST(7) = d;
            X87_ST(6) = yy;
            x87_compare(ctx, d, limit);
            ctx.eax = (ctx.eax & 0xffff0000u) | x87_status(ctx);
            ctx.ecx = p;
            ctx.edx = j;
            ctx.esi = i;
            if (inside) goto thps_occ_hit;
            goto loc_0003A411;
        }
    }
}
"""
assert hashlib.sha256(before.encode("ascii")).hexdigest() == "db198a2e666153937f15b586e7641768af46ca96bf0d2e228fb756bc2d5615cb"
assert before != current
prior = g["body"].replace(g["extra"], "").replace(g["include"], before).replace("__imp__sub_0003A350", "prior")
source = g["source"].split("int main() {")[0] + prior + r"""
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <algorithm>

static void direct(unsigned n,unsigned pos,unsigned plane,unsigned value,unsigned top,unsigned pc,bool cancel=false){
    X86Context c{},d{};
    uint8_t* base=a.data();
    setup(c,base,n,5,pc,top);
    for(unsigned i=0;i<pos;i++) X86_MEM32(table+92*i+12)=0;
    auto p=table+92*pos+16*plane;
    X86_MEM32(p+12)=value;
    if(cancel){
        // (2^60 - 2^60) + 1 differs from (2^60 + 1) - 2^60.
        X86_MEMF32(64)=-0x1p60f;
        X86_MEMF32(68)=1;
        X86_MEMF32(72)=0x1p60f;
        X86_MEMF32(p)=X86_MEMF32(p+4)=X86_MEMF32(p+8)=1;
    }
    std::memcpy(&d,&c,sizeof(c));
    std::memcpy(b.data(),base,2200);
    std::memcpy(b.data()+0x25bd98,base+0x25bd98,6200);
    std::memcpy(b.data()+0x2699e8,base+0x2699e8,4);
    baseline(c,base);
    __imp__sub_0003A350(d,b.data());
    assert(!std::memcmp(&c,&d,sizeof(c)));
    if(cancel && n==1 && pc) assert((d.eax&255)==(value>0x40000000u));
    assert(!std::memcmp(base,b.data(),2200));
    assert(!std::memcmp(base+0x25bd98,b.data()+0x25bd98,6200));
    ++tests;
}
static void guarded(unsigned last){
    // The next plane is inaccessible. Equality rejects the current row.
    auto* raw=(uint8_t*)VirtualAlloc(nullptr,0x301000,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE);
    assert(raw);
    auto* end=raw+0x25c000;
    uint8_t* base=end-table-16*(last+1);
    X86Context c{};
    setup(c,base,1,5,3,0);
    X86_MEM32(table+last*16+12)=0x3f800000;
    DWORD old;
    assert(VirtualProtect(end,4096,PAGE_NOACCESS,&old));
    __imp__sub_0003A350(c,base);
    assert(!(c.eax&255) && c.edx==last);
    assert(VirtualFree(raw,0,MEM_RELEASE));
}
using Fn=void(*)(X86Context&,uint8_t*);
static void bench(unsigned n,unsigned stop){
    X86Context init{};
    uint8_t* base=a.data();
    setup(init,base,n,5,3,2);
    // All earlier planes pass. Case 5 rotates the first failed plane,
    // case 6 hits the last row, and case 7 uses a moving point.
    for(unsigned i=0;i<n;i++){
        unsigned j=stop==5?i%5:stop==6?0:stop;
        if(stop==7){
            for(unsigned k=0;k<20;k++) X86_MEMF32(table+92*i+4*k)=float(int(bits()))*1e-9f;
        } else if(stop!=6 || i+1<n) X86_MEM32(table+92*i+16*j+12)=0x3f800000;
    }
    const auto repeat=1600000u/(8+n);
    double times[2][11], ratio[11];
    for(unsigned r=0;r<11;r++){
        uint64_t sum[2]{};
        for(unsigned turn=0;turn<2;turn++){
            unsigned which=(r+turn)&1;
            Fn fn=which?__imp__sub_0003A350:prior;
            X86Context c=init;
            for(unsigned k=0;k<n;k++) std::memset(base+table+92*k+80,0,12);
            auto t=std::chrono::steady_clock::now();
            for(unsigned i=0;i<repeat;i++){
                c.esp=init.esp;
                if(stop==7) X86_MEMF32(64)=float(int(i%257)-128)*0.125f;
                fn(c,base);
                sum[which]+=c.eax+c.edx+c.fsw;
            }
            times[which][r]=std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-t).count()/repeat;
        }
        assert(sum[0]==sum[1] && sum[0]);
        ratio[r]=times[1][r]/times[0][r];
    }
    for(auto& row:times) std::sort(row,row+11);
    std::sort(ratio,ratio+11);
    printf("rows=%u case=%u prior %.2f new %.2f ns/call paired ratio %.3f\n",
           n,stop,times[0][5],times[1][5],ratio[5]);
}
int main(){
    setbuf(stdout,nullptr);
    for(unsigned j=0;j<5;j++){
        guarded(j);
        for(unsigned n:{1u,8u,64u,65u})for(unsigned pc=0;pc<4;pc++)
        for(unsigned top=0;top<8;top++)
        for(unsigned v:{0x3f7fffffu,0x3f800000u,0x3f800001u,0x7f800000u,0xff800000u,
                        0x7fc12345u,0x7f812345u,0x80000000u,1u}){
            direct(n,0,j,v,top,pc);
            direct(n,n-1,j,v,top,pc);
        }
        for(unsigned pc=0;pc<4;pc++)for(unsigned v:{0x3fffffffu,0x40000000u,0x40000001u}){
            direct(1,0,j,v,7,pc,true);
            direct(64,63,j,v,0,pc,true);
        }
    }
    printf("PASS %u directed comparisons and five protected next planes\n",tests);
    for(unsigned stop:{0u,1u,4u,5u,6u,7u}) bench(16,stop);
    bench(1,0);
    bench(64,7);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-planes20-") as tmp:
    env=dict(os.environ,TMP=tmp,TEMP=tmp,TMPDIR=tmp)
    exe=Path(tmp,"planes.exe")
    subprocess.run(["g++","-std=c++20","-O2","-fno-strict-aliasing","-ffp-contract=off",
                    "-fomit-frame-pointer","-fno-math-errno","-Iwork/runtime","-Iwork/generated",
                    "-pipe","-x","c++","-","-o",exe],input=source.encode("ascii"),env=env,check=True)
    subprocess.run([exe],env=env,check=True,timeout=35)
