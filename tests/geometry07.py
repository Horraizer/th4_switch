"""Compare actual draw capture with the separate copy and scan path."""
from pathlib import Path
import os
import runpy
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
g = runpy.run_path("tests/geometry.py")
q = g["q"]
assert "bool copied = CaptureGeometry(s, c, indices, copy);" in q
src = g["probe"].split("int main()")[0]
alloc = q[q.index("// grows without zeroing"):q.index("constexpr size_t kHeaderCount")]
src = src.replace("struct Batch {", alloc + "struct Batch {").replace(
    "std::vector<uint8_t> bytes;", "std::vector<uint8_t, NoInit<uint8_t>> bytes;")
# Reconstruct the 0.6 range call sites for the baseline.
a = src.index("    bool CopyVertices(")
b = src.index("    uint32_t Put(", a)
old = src[src.index("        if (!(s.vs_handle & 1))", a):b]
for out in ("sp", "spans"):
    old = old.replace(f"s, c.a, first, span, ip, {out}, limits",
                      f"s, c.a, c.b, c.c, ip, {out}, &c.limits")
src = src[:a] + """    bool OldVertices(const State& s, Cmd& c) {
        constexpr bool bounded = false;  // no precomputed range in 0.6
        constexpr uint32_t kMaxCopy = 1u << 20;
        const auto* ip = c.d && c.c ? cur_->bytes.data() + c.data : nullptr;
""" + old + src[a:]
src = src.replace("    bool CaptureGeometry(", """    [[gnu::noinline]] bool Old(
        const State& s, Cmd& c, const uint8_t* indices, bool copy) {
        if (indices) {
            c.d = 1;
            c.data = Put(indices, size_t(c.c) * 2);
        }
        return copy && OldVertices(s, c);
    }
    [[gnu::noinline]] bool CaptureGeometry(""")
src += r"""
#include <chrono>
#include <cstdio>
int main(){
    Probe a,b;
    a.cur_=a.NewBatch(); b.cur_=b.NewBatch();
    auto& s=a.state_;
    g_native_polygons=true;
    s.vs_handle=0x142;
    s.streams[0]={32,24};
    s.base_vertex=3;
    kernel::W32(36,1024);
    kernel::W32(68,1600000);
    for(unsigned i=1024;i<sizeof(ram);++i) ram[i]=uint8_t(i*79);
    auto& v=a.cur_->bytes;
    auto& w=b.cur_->bytes;
    uint8_t buf[1024]{};
    unsigned cases=0;
    auto check=[&](uint32_t n,unsigned off,bool copy,bool wide){
        v.clear(); w.clear();
        a.previous_span_={}; b.previous_span_={};
        for(int z=0;z<3;++z){v.push_back(0); w.push_back(0);}
        auto* p=buf+off;
        uint16_t lo=65535,hi=0;
        for(unsigned i=0;i<n;i++){
            uint16_t x=wide ? (i==n-1?65535:0) : uint16_t(32760+(i*53)%101);
            if(!wide && i+1==n) x=off ? 32900 : 32751;
            std::memcpy(p+2*i,&x,2);
            lo=std::min(lo,x); hi=std::max(hi,x);
        }
        Cmd c{Op::Draw};c.a=6;c.b=37;c.c=n;
        Cmd d=c;
        unsigned before=scans;
        bool ok=a.CaptureGeometry(s,c,p,copy);
        assert(before==scans);
        assert(ok==b.Old(s,d,p,copy));
        assert(ok==(copy && n && !wide));
        assert(c.data==4 && c.data==d.data && c.size==d.size && c.d==d.d);
        assert(c.limits.lo==d.limits.lo && c.limits.hi==d.limits.hi);
        assert(!copy || !n || (c.limits.lo==lo && c.limits.hi==hi));
        assert(v.size()==w.size() && !std::memcmp(v.data()+4,p,2*n));
        if(ok) {
            // Ignore the uninitialized alignment gap after odd index counts.
            size_t at=(4+2*n+3)&~size_t(3);
            assert(!std::memcmp(v.data()+at,w.data()+at,v.size()-at));
        }
        if(n>=3 && copy){
            std::memset(p,0,2*n);
            v.reserve(v.capacity()+64);
            before=scans;
            a.play(c);
            assert(scans==before && !t_copies);
            if(!wide) {
                assert(a.out.index16 && a.out.index_count==n && a.out.base_vertex==-int(lo));
                assert(!std::memcmp(a.out.index_src,w.data()+4,n*2));
            } else assert(!a.out.index_count && a.out.draw_count==n);
        }
        ++cases;
    };
    for(unsigned n=0;n<=130;n++)for(unsigned off:{0u,1u,3u})check(n,off,true,false);
    check(15,1,false,false);
    check(17,1,true,true);
    s.vs_handle=1;
    s.vs=std::make_shared<VertexShader>();
    s.vs->inputs[0]={0,0,0x32};
    s.vs->inputs[3]={15,0,0x40};
    s.streams[15]={64,4};
    check(23,3,true,false);
    assert(a.out.buffer_count==2);
    s.vs_handle=0x142;
    s.streams[15]={};
    s.streams[0]={};
    Cmd bad{Op::Draw};bad.a=6;bad.c=7;
    assert(!a.CaptureGeometry(s,bad,buf,true) && !bad.size);
    s.streams[0]={32,24};
    Cmd plain{Op::Draw};plain.a=6;plain.b=9;plain.c=3;
    assert(a.CaptureGeometry(s,plain,nullptr,true) && !plain.d);
    a.play(plain);
    assert(a.out.draw_count==3 && !a.out.index_count);
    std::printf("PASS %u indexed cases, fallback, missing stream and plain draw\n",cases);
    using Clock=std::chrono::steady_clock;
    constexpr int N=128,R=360;
    uint16_t ix[N][256];
    v.reserve(1024*1024);
    for(unsigned n:{8u,17u,64u,91u,128u,256u}){
        for(unsigned j=0;j<N;j++)for(unsigned k=0;k<n;k++)ix[j][k]=uint16_t(j*n+k);
        double time[2][7];uint64_t sum[2]{};
        for(int r=0;r<7;r++)for(int turn=0;turn<2;turn++){
            int fast=(r+turn)&1;
            auto t=Clock::now();
            for(int it=0;it<R;it++){
                v.clear(); a.previous_span_={};
                for(int j=0;j<N;j++){
                    Cmd c{Op::Draw}; c.a=6;c.c=n;
                    auto* ip=reinterpret_cast<const uint8_t*>(ix[j]);
                    assert(fast ? a.CaptureGeometry(s,c,ip,true) : a.Old(s,c,ip,true));
                    sum[fast]+=c.size+c.limits.hi+v[c.data]+v[c.size-2];
                }
            }
            time[fast][r]=std::chrono::duration<double,std::nano>(Clock::now()-t).count()/(N*R);
        }
        for(auto& row:time)std::sort(row,row+7);
        assert(sum[0]&&sum[0]==sum[1]);
        std::printf("%u indices old %.1f fused %.1f ns\n",n,time[0][3],time[1][3]);
    }
    delete a.cur_;delete b.cur_;
}
"""
# Also run the two actual Switch loops with equivalent unsigned SSE4.1 operations.
sse = r"""
#include <cstdint>
#include <smmintrin.h>
using uint16x8_t=__m128i;
static auto vdupq_n_u16(unsigned x){return _mm_set1_epi16(short(x));}
static auto vld1q_u8(const uint8_t* p){return _mm_loadu_si128((const __m128i*)p);}
static void vst1q_u8(uint8_t* p,__m128i v){_mm_storeu_si128((__m128i*)p,v);}
static auto vreinterpretq_u16_u8(__m128i v){return v;}
#define vminq_u16 _mm_min_epu16
#define vmaxq_u16 _mm_max_epu16
static uint16_t vminvq_u16(__m128i v){return _mm_extract_epi16(_mm_minpos_epu16(v),0);}
static uint16_t vmaxvq_u16(__m128i v){return ~vminvq_u16(_mm_xor_si128(v,_mm_set1_epi16(-1)));}
"""
vector = src
for start in ("IndexBounds IndexRange(", "    void PutIndices("):
    i = vector.index("#ifdef __SWITCH__", vector.index(start))
    vector = vector[:i] + vector[i:].replace("#ifdef __SWITCH__", "#if 1", 1)
with tempfile.TemporaryDirectory(prefix="th4-index07-") as tmp:
    for name, body in (("scalar", src), ("simd", sse + vector)):
        print(name, flush=True)
        exe = Path(tmp) / (name + ".exe")
        subprocess.run(["g++", "-std=c++20", "-O2", "-msse4.1", "-Iwork/runtime",
                        "-x", "c++", "-", "-o", str(exe)], input=body.encode("ascii"), check=True)
        subprocess.run([exe], check=True, timeout=25)
