from pathlib import Path
import os, subprocess, tempfile

os.chdir(Path(__file__).resolve().parents[1])
h = Path("work/switch/gfx_common.h").read_text("ascii")
r = Path("work/runtime/gpu/shaders.cpp").read_text("ascii")
old = Path("refs/fnr/switch/gfx_common.h").read_text("utf-8-sig")

def part(s, start, end):
    i = s.index(start)
    return s[i:s.index(end, i)]

cpp = r"""
#include "gpu/shaders.h"
#include "gpu/texture.h"
#include "render_cache.h"
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <memory>
#include <new>
std::vector<uint8_t> ram(12u<<20);
namespace kernel { void* HostPtr(uint32_t a){return ram.data()+a;} }
namespace gpu {
""" + part(r,"uint64_t Hash(", "PixelKey MakePixelKey") + """
namespace ref {
""" + part(old,"constexpr uint32_t kSigWholeMax","// What a texture") + """
}
""" + part(h,"constexpr uint32_t kSigWholeMax","template <class Target>") + r"""
}
using namespace gpu;
static std::unique_ptr<WholeChecks> cache(new WholeChecks);
static uint64_t currentSig(uint32_t a,uint32_t n){
    const auto v=TextureSig(cache.get(),a,n);
    assert(v==TextureSig(nullptr,a,n));
    return v;
}
struct Tex {
    thps::GuestWrites writes;
    uint64_t sampled=0, sig=0, frame=0, palette=0, lock=0, whole=0;
};
bool bind(Tex& t, bool fresh, uint64_t frame, uint64_t epoch, uint64_t palette,
          uint32_t n, uint32_t every, bool baseline) {
    TextureDesc d{};
    d.data=19;
    return thps::NeedsUpload(t,!fresh,frame,palette,epoch,every,d.data,
        [&]{return epoch;},[&]{return MemSigSampled(d.data,n);},
        [&](uint64_t e){return (baseline?ref::MemSig:currentSig)(d.data,n)^LockSig(t,d,n,e);});
}
void verify(uint32_t a,uint32_t n) {
    auto sig=ref::MemSig(a,n);
    assert(currentSig(a,n)==sig);
    assert(currentSig(a,n)==sig);
    for(unsigned k:{0u,n/2,n-1}){
        ram[a+k]^=128;
        auto other=ref::MemSig(a,n);
        assert(currentSig(a,n)==other);
        if(n<=65536)assert(other!=sig);
        ram[a+k]^=128;
        assert(currentSig(a,n)==sig);
    }
}
int main(){
    uint32_t x=37;
    auto next=[&]{return x=x*1664525u+1013904223u;};
    for(auto& v:ram)v=uint8_t(next()>>24);
    {
        std::unique_ptr<WholeChecks> w(new WholeChecks);
        auto probe=[&](uint32_t key,uint32_t offset,uint32_t n){
            auto ptr=ram.data()+offset;
            auto seed=Hash(&n,4);
            assert(w->Check(key,ptr,n,seed)==Hash(ptr,n,seed));
        };
        probe(0,0,65536);
        probe(0,0,65536);
        assert(w->end==65536);
        for(unsigned i=1;i<=64;i++)probe(i,i*65536,65536);
        assert(w->end==65u*65536);
        // Slot zero still holds the old signature. Its bytes were replaced.
        probe(0,64*65536,65536);
        assert(w->slots[0].retry>0);
        uint32_t collision=1;
        while((collision*2654435769u)>>20)++collision;
        for(int i=0;i<10;i++)probe(0,0,4097);
        ram[4096]^=1;
        probe(collision,0,4097);
        ram[4096]^=1;
    }
    for(unsigned n:{1,1023,1024,1025,4095,8192,16387,65535,65536,65537,1048576})
        for(unsigned a:{0,1,7,13,64,127})verify(a,n);
    for(unsigned i=0;i<700;i++){
        uint32_t a=next()%(8u<<20);
        uint32_t n=1024+next()%64513;
        assert(currentSig(a,n)==ref::MemSig(a,n));
    }
    for(unsigned n:{1024,24577,65536,65537,262144})
        for(unsigned every:{1,4}){
            Tex a,b;
            for(unsigned i=0;i<120;i++){
                if(i%9==1)ram[19+n/2]^=64;
                auto check=[&](Tex& t,bool ref){return bind(t,!i,i/2,1+i/11,i/13,n,every,ref);};
                auto v=check(a,true);
                assert(v==check(b,false));
                assert(a.sig==b.sig&&a.sampled==b.sampled&&a.whole==b.whole);
            }
        }
    assert(cache->reused && cache->reused < cache->compared);
    puts("PASS exact texture signatures, mutation, lengths, epochs and palette");
}
"""
with tempfile.TemporaryDirectory(prefix="th4-tex06-") as tmp:
    env=dict(os.environ,TEMP=tmp,TMP=tmp,TMPDIR=tmp)
    exe=Path(tmp)/"sig.exe"
    subprocess.run(["g++","-std=c++20","-O2","-Iwork/runtime","-Iwork/switch",
                    "-x","c++","-","-o",str(exe)],input=cpp.encode("ascii"),env=env,check=True)
    subprocess.run([exe],cwd=tmp,env=env,check=True,timeout=25)
