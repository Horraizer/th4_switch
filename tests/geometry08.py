"""Exercise the real geometry producer, replay and deko slot allocator without a GPU."""
from pathlib import Path
import os
import runpy
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
g = runpy.run_path("tests/geometry.py")
source = g["probe"].split("int main()")[0]
core = Path("work/switch/dk_core.cpp").read_text("ascii")
backend = Path("work/switch/deko.cpp").read_text("ascii")
assert core.index("dkFenceWait(&s.fence") < core.index("s.vertices.Begin(") < core.index("s.upload_used = s.upload_flushed = 0")
assert "void Core::EndWork() {\n    FlushUploads();" in core
assert "void Core::SubmitPartial() {\n    FlushUploads();" in core
assert "core_.StaticVertex(b.src, b.bytes, need)" in backend
assert "core_.StaticVertex(a.index_src, ibytes, need)" in backend
assert "thps::replay_geometry = b->geometry.view;" in g["q"]
assert "thps::replay_geometry = {};" in g["q"]


def section(start, end):
    i = core.index(start)
    return core[i:core.index(end, i)]


source += r"""
#include <cstdio>
#include <chrono>
using DkGpuAddr = uint64_t;
struct Upload { uint8_t* cpu; DkGpuAddr gpu; };
static unsigned Align(unsigned n, unsigned a) { return (n+a-1) & ~(a-1); }
static void Log(const char*, ...) {}
constexpr unsigned Slice = 5u << 20;
static uint8_t backing[3*Slice], visible[3*Slice];
static size_t flushed;
static void dkMemBlockFlushCpuCache(uint8_t* base, unsigned offset, unsigned bytes) {
    assert(base==backing && bytes && uint64_t(offset)+bytes<=sizeof(backing));
    std::memcpy(visible+offset, base+offset, bytes);
    flushed+=bytes;
}
struct Core {
    struct Slot {
        thps::GeometryMirror vertices;
        unsigned upload_used=0, upload_flushed=0;
    } slots_[3];
    struct { unsigned upload_mb=5; bool upload_cached=true; } config_;
    struct { unsigned upload_full=0; } stats_;
    unsigned slot_=0;
    uint8_t* upload_cpu_=backing;
    uint8_t* upload_=backing;
    DkGpuAddr upload_gpu_=0x100000000ull;
    bool open_=true;
    void Begin(unsigned i) {
        slot_=i;
        auto& s=slots_[slot_];
""" + section("    s.vertices.Begin(", "    // dkCmdBufClear") + r"""
    }
    void FlushUploads();
    Upload Reserve(uint32_t,uint32_t);
    DkGpuAddr StaticVertex(const void*,uint32_t,uint32_t);
    uint32_t UploadFree() const;
};
""" + section("void Core::FlushUploads()", "void Core::EndWork()") + section(
    "Upload Core::Reserve(", "DkMemBlock Core::CreateReadbackBlock") + r"""
static void slots() {
    Core c;
    thps::GeometryStore cache;
    cache.Enable();
    thps::GeometryBatch batch;
    uint32_t at;
    uint8_t buf[257];
    std::memset(buf,19,sizeof(buf));
    assert(cache.Capture(batch,1,8,sizeof(buf),buf,at) && at==0);
    const auto first=batch.view;
    assert(first.size==272);
    thps::replay_geometry=first;
    for (unsigned i : {0u,1u,2u,0u}) {
        c.Begin(i);
        assert(!c.StaticVertex(buf,32,1));
        assert(!c.StaticVertex(first.data+1,16,1));
        assert(!c.StaticVertex(first.data+256,17,1));
        assert(!c.StaticVertex(first.data,257,Slice));
        assert(c.UploadFree()==Slice);
        auto gpu=c.StaticVertex(first.data,257,2048);
        unsigned offset=i*Slice+Slice-thps::kGeometryBytes;
        assert(gpu==c.upload_gpu_+offset);
        assert(c.UploadFree()==Slice-thps::kGeometryBytes);
        c.FlushUploads();
        assert(!std::memcmp(visible+offset,buf,sizeof(buf)));
        assert(!c.Reserve(Slice,16).cpu);
        assert(c.StaticVertex(first.data,257,2048)==gpu);
        c.FlushUploads();
    }
    assert(flushed==3*first.size);
    // Partial submit, then another batch in the same work.
    buf[255]=27;
    assert(cache.Capture(batch,2,9,sizeof(buf),buf,at) && at==first.size);
    thps::replay_geometry=batch.view;
    auto g=c.StaticVertex(batch.view.data+at,257,1024);
    assert(g && !std::memcmp(backing+(g-c.upload_gpu_),buf,257));
    c.FlushUploads();
    assert(flushed==4*first.size);
    assert(visible[Slice-thps::kGeometryBytes+255]==19);
    assert(visible[g-c.upload_gpu_+255]==27);
    // A new generation may only replace the old bytes after slot reuse.
    thps::replay_geometry.generation+=500;
    assert(!c.StaticVertex(batch.view.data,257,1024));
    c.Begin(0);
    assert(c.StaticVertex(batch.view.data,257,1024));
    c.FlushUploads();
    assert(flushed==6*first.size);
    // A staging upload may borrow the entire slot, invalidating the mirror.
    c.Begin(0);
    auto big=c.Reserve(Slice,4);
    assert(big.cpu && c.UploadFree()==0);
    std::memset(big.cpu,17,Slice);
    assert(!c.StaticVertex(batch.view.data,257,1));
    c.FlushUploads();
    c.Begin(0);
    assert(c.StaticVertex(batch.view.data,257,1));
    c.FlushUploads();
    assert(visible[Slice-thps::kGeometryBytes+255]==19);
    c.Begin(1);
    c.config_.upload_cached=false;
    assert(!c.StaticVertex(batch.view.data,257,1) && c.UploadFree()==Slice);
    thps::replay_geometry={};
}
static void pressure() {
    thps::GeometryStore cache;
    thps::GeometryBatch b;
    uint32_t at=0;
    std::vector<uint8_t> src(65537,0x51);
    assert(!cache.Capture(b,1,12,128,src.data(),at));
    cache.Enable();
    assert(!cache.Capture(b,1,12,127,src.data(),at));
    assert(!cache.Capture(b,1,12,65537,src.data(),at));
    for (unsigned i=1;i<=64;i++)
        assert(cache.Capture(b,i,16*i,65536,src.data(),at) && at==(i-1)*65536u);
    auto gen=b.view.generation;
    assert(b.view.size==thps::kGeometryBytes);
    assert(!cache.Capture(b,65,999,256,src.data(),at));
    cache.Retire(63);
    src[0]++;
    assert(!cache.Capture(b,66,16,256,src.data(),at));
    assert(b.view.generation==gen && b.view.data[0]==0x51);
    cache.Retire(64);
    assert(cache.Capture(b,67,16,256,src.data(),at));
    assert(!at && b.view.generation!=gen && b.view.data[0]==0x52);
    // Searching for the third item in a saturated bucket must fall back.
    thps::GeometryBatch hits;
    unsigned rejected=0;
    for (unsigned i=0;i<16384;i++)
        rejected+=!cache.Capture(hits,68,1000+256*i,128,src.data(),at);
    assert(rejected && hits.view.size<thps::kGeometryBytes);
}
static void pipeline() {
    Probe p;
    p.geometry_.Enable();
    p.cur_=p.NewBatch();
    auto& s=p.state_;
    g_native_polygons=true;
    s.vs_handle=0x142;
    s.streams[0]={32,24};
    kernel::W32(36,1024);
    auto* first=ram+1024;
    std::memset(first,9,24*32);
    uint16_t ids[32];
    for (int i=0;i<32;i++) ids[i]=i;
    auto capture = [&](bool enabled=true) {
        Cmd c{Op::Draw}; c.a=6; c.c=32;
        assert(p.CaptureGeometry(s,c,(uint8_t*)ids,enabled)==enabled);
        return c;
    };
    auto a=capture();
    assert(a.d>=2 && !p.perf_copied_bytes_);
    auto* one=p.cur_;
    p.cur_=p.NewBatch();
    auto b=capture();
    assert(b.d==a.d && p.geometry_.reused==768 && p.geometry_.index_reused==64);
    first[767]=11;
    ids[16]=3;
    auto d=capture();
    assert(d.d==1 && p.perf_copied_bytes_==768);
    first[767]=15;
    ids[16]=18;
    p.cur_->bytes.reserve(400000);
    auto* two=p.cur_;
    p.cur_=one;
    p.play(a);
    assert(p.out.buffers[0].src[767]==9 && !std::memcmp(p.out.index_src, one->geometry.view.data,64));
    one->geometry.Clear();
    p.cur_=two;
    p.play(b);
    assert(p.out.buffers[0].src[767]==9 && ((const uint16_t*)p.out.index_src)[16]==16);
    p.play(d);
    assert(p.out.buffers[0].src[767]==11 && ((const uint16_t*)p.out.index_src)[16]==3);
    p.play(capture(false));
    assert(p.out.buffers[0].src[767]==15 && ((const uint16_t*)p.out.index_src)[16]==18);
    // Simultaneous stream copies, including one ordinary changed range.
    s.vs_handle=1;
    s.vs=std::make_shared<VertexShader>();
    s.vs->inputs[0]={0,0,0x32};
    s.vs->inputs[3]={15,0,0x40};
    s.streams[15]={64,4};
    kernel::W32(68,4096);
    std::memset(ram+4096,17,128);
    ids[16]=16;
    auto f=capture();
    ram[4096+63]=31;
    auto g=capture();
    ram[4096+63]=55;
    p.play(f);
    assert(p.out.buffer_count==2 && p.out.buffers[1].src[63]==17);
    p.play(g);
    assert(p.out.buffers[1].src[63]==31);
    two->geometry.Clear();
    // Unsigned extremes, unaligned indices and a draw too sparse for raw upload.
    s.vs_handle=0x142;
    s.streams[15]={};
    uint8_t raw[65];
    ids[3]=65535;
    std::memcpy(raw+1,ids,64);
    Cmd big{Op::Draw}; big.a=6;big.c=32;
    assert(!p.CaptureGeometry(s,big,raw+1,true));
    assert(big.d>=2 && big.limits.lo==0 && big.limits.hi==65535);
    std::memset(raw,0,sizeof(raw));
    p.play(big);
    assert(p.out.draw_count==32 && !p.out.index_count);
    two->geometry.Clear();
    delete one;
    delete two;
}
static void bench() {
    using Clock=std::chrono::steady_clock;
    constexpr unsigned N=1600;
    Probe p[2];
    for(auto& q:p) {
        q.cur_=q.NewBatch();
        q.cur_->bytes.reserve(3<<20);
        q.state_.vs_handle=0x142;
        q.state_.streams[0]={32,24};
    }
    p[1].geometry_.Enable();
    uint16_t ix[N][54];
    for(unsigned j=0;j<N;j++)for(unsigned i=0;i<54;i++)ix[j][i]=(i*7)%40;
    for(unsigned i=1024;i<sizeof(ram);++i)ram[i]=uint8_t(i*73);
    kernel::W32(36,1024);
    double times[2][9];
    unsigned long long sums[2]{};
    for(int r=0;r<9;r++)for(int turn=0;turn<2;turn++) {
        int fast=(r+turn)&1;
        auto& q=p[fast];
        auto start=Clock::now();
        for(unsigned frame=0;frame<60;frame++) {
            q.previous_span_={};
            q.cur_->bytes.clear();
            for(unsigned j=0;j<N;j++) {
                q.state_.base_vertex=j*40;
                Cmd c{Op::Draw}; c.a=6; c.c=54;
                bool valid=q.CaptureGeometry(q.state_,c,(uint8_t*)ix[j],true);
                assert(valid);
                sums[fast]+=c.limits.hi;
            }
        }
        times[fast][r]=std::chrono::duration<double,std::nano>(Clock::now()-start).count()/(60*N);
    }
    assert(sums[0]==sums[1] && sums[0] && p[1].geometry_.reused>0);
    for (auto& t:times) std::sort(t,t+9);
    std::printf("PC capture median ns/draw, uncached %.1f, cached %.1f, batch bytes %zu to %zu\n",
        times[0][4],times[1][4],p[0].cur_->bytes.size(),p[1].cur_->bytes.size());
    for(auto& q:p)delete q.cur_;
}
int main(int argc, char**) {
    g_native_polygons=true;
    if(argc==2) { bench(); return 0; }
    slots();
    pressure();
    pipeline();
    std::puts("PASS static vertex/index mutation, replay, exhaustion, slot fences and staging fallback");
}
"""
with tempfile.TemporaryDirectory(prefix="th4-geometry08-") as tmp:
    exe = Path(tmp) / "static.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-x", "c++", "-", "-o", exe],
                   input=source.encode("ascii"), check=True)
    env = dict(os.environ)
    env.pop("THPS_VERIFY_STATIC", None)
    subprocess.run([exe], check=True, env=env, timeout=25)
    if "--bench" in sys.argv:
        subprocess.run([exe,"bench"], check=True, env=env, timeout=25)
