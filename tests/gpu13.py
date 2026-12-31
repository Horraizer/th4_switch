"""Exercise production draw-constant reuse and ring allocation against the original."""
from pathlib import Path
import os, subprocess, tempfile

os.chdir(Path(__file__).resolve().parents[1])
s = Path("work/switch/deko.cpp").read_text("ascii")
r = Path("refs/fnr/switch/deko.cpp").read_text("utf-8-sig")
core = Path("work/switch/dk_core.cpp").read_text("ascii")
header = Path("work/switch/dk_core.h").read_text("ascii")


def part(src, a, b):
    i = src.index(a)
    return src[i:src.index(b, i)]


def fn(src, a):
    return part(src, a, "\n}") + "\n}\n"


assert "direct && last.at" in s and "last.data.assign(" in r and "direct && last.at" not in r
assert "upload_gen_++" in fn(s, "void DekoBackend::BeginWork(")
assert "BeginWork();" in fn(s, "void DekoBackend::Submit(")
partial = fn(core, "void Core::SubmitPartial(")
assert "FlushUploads();" in partial and "upload_used" not in partial
cpp = r"""
#include "gpu/shaders.h"
#include "gpu/geometry08.h"
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
using DkGpuAddr = uint64_t;
constexpr uint64_t DK_GPU_ADDR_INVALID=0;
constexpr unsigned DK_UNIFORM_BUF_ALIGNMENT=256;
#define LOGE(...) ((void)0)
namespace dk {
static unsigned Align(unsigned n,unsigned a){return (n+a-1)&~(a-1);}
static void Log(const char*,...){}
static void dkMemBlockFlushCpuCache(uint8_t*,unsigned,unsigned){}
""" + part(header,"struct Upload {","// a piece of the image heap") + r"""
struct Core {
    struct Slot {
        thps::GeometryMirror vertices;
        unsigned upload_used=0, upload_flushed=0;
    } slots_[3];
    struct { unsigned upload_mb=5; bool upload_cached=true; } config_;
    const auto& config() const {return config_;}
    struct { unsigned upload_full=0; } stats_;
    std::vector<uint8_t> ring=std::vector<uint8_t>(15u<<20);
    uint8_t* upload_cpu_=ring.data();
    uint8_t* upload_=ring.data();
    void FlushUploads();
    DkGpuAddr upload_gpu_=0x100000000ull;
    unsigned slot_=0;
    bool open_=true;
    bool WorkOpen() const {return open_;}
    void Next() {
        slot_=(slot_+1)%3;
        auto& s=slots_[slot_];
""" + part(core,"    s.vertices.Begin(", "    // dkCmdBufClear") + r"""
    }
    Upload Reserve(uint32_t,uint32_t);
};
""" + fn(core,"Upload Core::Reserve(") + fn(core,"void Core::FlushUploads(") + r"""
}
namespace gpu {
std::atomic<bool> g_reuse_constants{true};
""" + part(s,"constexpr uint32_t kUboRange =", "constexpr DkImageFormat kBgra") + part(
    s,"struct Upload {","// ---- the uam worker") + r"""
struct DekoBackend {
    dk::Core core_;
    uint64_t upload_gen_=1,const_reused_=0,const_uploaded_=0,upload_bytes_=0;
    void BeginWork(){core_.Next(); ++upload_gen_;}
    void Submit(bool){BeginWork();}
    Upload Reserve(uint32_t,uint32_t);
    Upload Constants(const void*, size_t);
""" + part(s,"    struct LastConstants {","    // what last_dc_") + r"""
    Upload ConstantsReused(LastConstants&,const void*,size_t,uint64_t);
    Upload Baseline(LastConstants&,const void*,size_t,uint64_t);
};
""" + fn(s,"Upload DekoBackend::Reserve(") + fn(s,"Upload DekoBackend::Constants(") + fn(
    s,"Upload DekoBackend::ConstantsReused(") + fn(
    r,"Upload DekoBackend::ConstantsReused(").replace("::ConstantsReused(", "::Baseline(") + r"""
}
using namespace gpu;
static void check(bool cached){
    DekoBackend ref,cur;
    ref.core_.config_.upload_cached=cur.core_.config_.upload_cached=cached;
    uint8_t src[kUboRange+1]{};
    const size_t full=sizeof(DrawConstants), small=DrawConstantBytes(false);
    auto call=[&](size_t n,bool vs=false,uint64_t gen=0) {
        auto& a=vs?ref.last_vsc_:ref.last_dc_;
        auto& b=vs?cur.last_vsc_:cur.last_dc_;
        Upload x=ref.Baseline(a,src,n,gen);
        Upload y=cur.ConstantsReused(b,src,n,gen);
        assert(x && y && x.gpu==y.gpu && !std::memcmp(x.cpu,y.cpu,kUboRange));
        assert(ref.const_reused_==cur.const_reused_ && ref.const_uploaded_==cur.const_uploaded_);
        assert(ref.upload_bytes_==cur.upload_bytes_ && a.gen==b.gen && a.bytes==b.bytes);
        if(cached && !vs && n<=kUboRange) assert(a.data.size()==n && b.data.empty());
        else assert(a.data==b.data);
    };
    call(full); call(full);
    for(auto* b:{&ref,&cur}) {
        b->core_.FlushUploads();
        auto& slot=b->core_.slots_[0];
        assert(slot.upload_flushed==(cached?slot.upload_used:0));
        auto v=b->Reserve(24*71,16);
        assert(v);
        std::memset(v.cpu,0xab,24*71);
    }
    call(full);
    for(size_t i:{size_t(0),full/2,full-1}) {++src[i]; call(full); call(full);}
    call(small); ++src[small]; call(small); call(full);
    call(kUboRange,true,77); call(kUboRange,true,77); call(kUboRange,true);
    call(kUboRange,true); call(sizeof(src)); ++src[kUboRange]; call(sizeof(src));
    call(full); call(full);
    g_reuse_constants=false; call(full); call(full); g_reuse_constants=true;
    ref.BeginWork(); cur.BeginWork();
    cur.last_dc_.at.cpu=reinterpret_cast<uint8_t*>(uintptr_t(1));
    call(full);
    if(!cached) {
        auto* p=cur.last_dc_.at.cpu;
        cur.last_dc_.at.cpu=src;
        ++src[full-1];
        call(full);
        assert(cur.last_dc_.at.cpu!=p);
    }
    for(unsigned i=0;i<11000;++i) {
        if(i%3) src[(i*131)%full]^=1;
        call(i%5?full:small);
    }
    assert(cur.upload_gen_>5 && cur.core_.ring==ref.core_.ring);
}
template<bool fast>
double bench(DekoBackend& b,unsigned period) {
    DrawConstants c{};
    auto t=std::chrono::steady_clock::now();
    for(unsigned i=1;i<=50000;++i) {
        if(i%period==0) c.misc[0]=float(i);
        auto u=fast?b.ConstantsReused(b.last_dc_,&c,sizeof(c),0):b.Baseline(b.last_dc_,&c,sizeof(c),0);
        asm volatile("" : : "r"(u.cpu) : "memory");
    }
    return std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-t).count()/50000;
}
int main(){
    check(false); check(true);
    printf("PASS cached/uncached, full comparison, generation, wrap and VSC. DC bytes=%zu\n",sizeof(DrawConstants));
    DekoBackend a,b;
    for(unsigned p:{1u,4u,100000u}) {
        double x[7],y[7];
        for(int i=0;i<7;++i){
            if(i&1){y[i]=bench<true>(b,p);x[i]=bench<false>(a,p);}
            else {x[i]=bench<false>(a,p);y[i]=bench<true>(b,p);}
        }
        std::sort(x,x+7);std::sort(y,y+7);
        printf("period=%u host median ns/call %.1f -> %.1f\n",p,x[3],y[3]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-gpu13-") as tmp:
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    exe = Path(tmp) / "constants.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-x", "c++", "-", "-o", str(exe)],
                   input=cpp.encode("ascii"), env=env, check=True)
    subprocess.run([exe], cwd=tmp, env=env, check=True, timeout=30)
