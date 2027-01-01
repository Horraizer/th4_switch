"""Exercise both production WholeChecks paths and time unchanged inputs."""
import os, subprocess, sys, tempfile
from pathlib import Path

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, str(Path("tools").resolve()))
import gpu20

s = Path("work/switch/deko.cpp").read_text("ascii")
h = Path("work/switch/gfx_common.h").read_text("ascii")
r = Path("work/runtime/gpu/shaders.cpp").read_text("ascii")
base = gpu20.deko(s, str.replace, reverse=True)
assert base != s and gpu20.deko(base, str.replace) == gpu20.deko(s, str.replace) == s
assert s.index('#include "render_cache.h"') < s.index(gpu20.CODE)
assert "Slot slots[4096]" in h and "Check(uint32_t data, const uint8_t* p," in h
assert h.count("thps::SnapshotEqual(bytes + (m.pos % cap), p, n)") == 1
common = h[h.index("constexpr uint32_t kSigWholeMax"):h.index("// What a texture")]
cpp = r"""
#include "gpu/shaders.h"
#include "render_cache.h"
#include <cassert>
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <memory>
std::vector<uint8_t> ram(8u<<20);
namespace kernel { void* HostPtr(uint32_t a){return ram.data()+(a&0x7fffff);} }
namespace gpu {
""" + r[r.index("uint64_t Hash("):r.index("PixelKey MakePixelKey")] + """
namespace old {
""" + common + """
}}
""" + gpu20.CODE + """
namespace gpu { namespace now {
""" + common + r"""
}}
using namespace gpu;
template<class C, class F>
double run(F sig, unsigned count, unsigned n, unsigned reps) {
    std::unique_ptr<C> c(new C);
    auto pass=[&]{
        uint64_t sum=0;
        for(unsigned j=0;j<count;j++) {
            asm volatile("" ::: "memory");
            sum+=sig(c.get(),j*n,n);
        }
        return sum;
    };
    auto expected=pass();
    using Clock=std::chrono::steady_clock;
    auto t=Clock::now();
    uint64_t sum=0;
    for(unsigned i=0;i<reps;i++) sum+=pass();
    double sec=std::chrono::duration<double>(Clock::now()-t).count();
    assert(sum==expected*reps && c->reused==uint64_t(count)*n*reps);
    return sec*1e9/(reps*count);
}
void bench(unsigned count,unsigned n){
    double a[7],b[7];
    auto reps=(96u<<20)/(count*n);
    for(unsigned i=0;i<7;i++){
        auto first=[&]{a[i]=run<old::WholeChecks>(old::TextureSig,count,n,reps);};
        auto second=[&]{b[i]=run<now::WholeChecks>(now::TextureSig,count,n,reps);};
        if(i&1){second();first();}else{first();second();}
    }
    std::sort(a,a+7);
    std::sort(b,b+7);
    printf("%ux%u B, median ns/check %.2f -> %.2f\n",count,n,a[3],b[3]);
}
int main(){
    unsigned x=3;
    for(auto& v:ram) v=(x=x*1664525u+1013904223u)>>24;
    auto a=std::make_unique<old::WholeChecks>();
    auto b=std::make_unique<now::WholeChecks>();
    auto probe=[&](unsigned key,unsigned n) {
        auto value=old::TextureSig(a.get(),key,n);
        assert(value==now::TextureSig(b.get(),key,n));
        assert(value==now::TextureSig(nullptr,key,n));
        assert(a->compared==b->compared && a->reused==b->reused && a->end==b->end);
        auto i=(key*2654435769u)>>20;
        auto& l=a->slots[i];
        auto& r=b->slots[i];
        assert(l.pos==r.pos && l.size==r.size && l.retry==r.retry && l.sig==r.sig);
    };
    // Ring wrap and stale slot pointing at identical replacement bytes.
    for(unsigned i=0;i<=64;i++) probe(i*65536,65536);
    assert(b->end==65u*65536);
    std::memcpy(ram.data(),ram.data()+(4u<<20),65536);
    probe(0,65536);
    assert(b->slots[0].retry==7);
    for(int i=0;i<9;i++) probe(0,4097);
    unsigned collision=4097;
    while((collision*2654435769u)>>20) ++collision;
    std::memcpy(ram.data()+collision,ram.data(),4097);
    probe(collision,4097);
    ram[collision+4096]^=1;
    probe(collision,4097);
    assert(b->slots[0].retry==7);
    for(unsigned n:{0,1023,1024,1025,2047,4096,16385,65535,65536,65537,262144}){
        for(unsigned j=0;j<11;j++) probe(17,n);
        for(unsigned i:{0u,n/2,n?n-1:0}){
            probe(0x800011,n);
            ram[17+i]^=128;
            probe(17,n);
            probe(0x800011,n);
            for(unsigned j=0;j<9;j++) probe(17,n);
        }
    }
    assert(b->reused && b->reused<b->compared);
    // Check every byte, including vector boundaries and unaligned tails.
    for(unsigned n:{0,1,127,128,129,255,256,257,1024,4097,65535,65536}){
        auto p=ram.data()+3;
        const auto* q=ram.data()+100013;
        std::memcpy(p,q,n);
        assert(thps::SnapshotEqual(p,q,n));
        for(unsigned i=0;i<n;i++){
            p[i]^=1u<<(i&7);
            assert(!thps::SnapshotEqual(p,q,n));
            p[i]^=1u<<(i&7);
        }
        if(n>=512){
            p[0]^=1;
            p[256]^=1;
            assert(!thps::SnapshotEqual(p,q,n));
        }
    }
    // Recreate an empty backend after guest bytes have changed.
    b.reset(new now::WholeChecks);
    ram[1024]^=1;
    assert(!b->end && now::TextureSig(b.get(),0,8192)==old::MemSig(0,8192));
    assert(b->end==8192 && !b->reused);
    puts("PASS exact texture comparison, mutations, aliases, fallback, retry and eviction");
    bench(8,1024);
    bench(8,16384);
    bench(64,16384);
    bench(64,65536);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-gpu20-") as tmp:
    env = dict(os.environ, TEMP=tmp, TMP=tmp, TMPDIR=tmp)
    exe = Path(tmp)/"gpu20.exe"
    subprocess.run(["g++","-std=c++20","-O2","-Iwork/runtime","-Iwork/switch",
                    "-x","c++","-","-o",str(exe)],input=cpp.encode("ascii"),env=env,check=True)
    subprocess.run([exe],cwd=tmp,env=env,check=True,timeout=30)
