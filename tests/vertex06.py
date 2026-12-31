"""Compare the generated queue with its general path, including wire bytes."""
from pathlib import Path
import os
import runpy
import sys
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
g = runpy.run_path("tests/geometry.py")
src = g["probe"].split("int main()")[0]
a = src.index("    bool CopyVertices(")
b = src.index("    uint32_t Put(", a)
old = src[a:b].replace("CopyVertices(", "Baseline(")
i = old.index("        if (!(s.vs_handle & 1))")
j = old.index("        std::array<StreamSpan, 16> spans;", i)
old = (old[:i] + old[j:]).replace("constexpr size_t streams = 16;",
                                  "const size_t streams = (s.vs_handle & 1) ? 16 : 1;")
src = src[:b] + old + src[b:]
src = src.replace("    bool CopyVertices(", "    [[gnu::noinline]] bool CopyVertices(")
src = src.replace("    bool Baseline(", "    [[gnu::noinline]] bool Baseline(")
src += r"""
#include <cstdio>
#include <chrono>
int main() {
    Probe p, ref;
    p.cur_=p.NewBatch(); ref.cur_=ref.NewBatch();
    auto& s=p.state_;
    g_native_polygons=true;
    kernel::W32(36,1024);
    for (unsigned i=1024;i<sizeof(ram);++i) ram[i]=uint8_t(i*37);
    auto& v=p.cur_->bytes;
    auto& w=ref.cur_->bytes;
    unsigned cases=0;
    for (auto f : {2u,4u,0x142u,0x152u,0x242u,0x10002u})
    for (unsigned stride : {0u,3u,12u,23u,24u,28u,48u})
    for (int indexed : {0,1}) {
        s.vs_handle=f;
        s.streams[0]={32,stride};
        s.base_vertex=3;
        uint16_t ix[]={4,2,7,8,3};
        for (int k=0;k<3;k++) {
            Cmd c{Op::Draw};
            c.a=6; c.b=5; c.c=5;
            if (indexed) {
                c.d=1;
                c.data=p.Put(ix,sizeof(ix));
                assert(c.data==ref.Put(ix,sizeof(ix)));
                ix[0]=999;
            }
            Cmd d=c;
            unsigned before=scans;
            assert(p.CopyVertices(s,c) && ref.Baseline(s,d));
            assert(scans==before+2*indexed);
            assert(c.size==d.size && v==w && p.perf_copied_bytes_==ref.perf_copied_bytes_);
            assert(c.limits.lo==d.limits.lo && c.limits.hi==d.limits.hi);
            auto e=p.previous_span_[0];
            if (k==1) ram[e.span.from+e.span.bytes-1]^=1;
            assert(v[e.at+e.span.bytes-1] == (ram[e.span.from+e.span.bytes-1] ^ (k==1)));
            ix[0]=4;
            ++cases;
        }
    }
    s.vs_handle=0x142;
    s.streams[0]={32,24};
    for (auto count : {0u,43691u}) {
        Cmd c{Op::Draw}; c.a=6; c.c=count;
        auto n=v.size();
        assert(!p.CopyVertices(s,c) && !c.size && v.size()==n);
    }
    s.streams[0].vb=0;
    Cmd bad{Op::Draw}; bad.a=6; bad.c=4;
    assert(!p.CopyVertices(s,bad));
    s.vs_handle=1;
    s.vs=std::make_shared<VertexShader>();
    s.vs->inputs[0]={0,0,0x32};
    s.vs->inputs[3]={15,0,0x40};
    s.streams[0]={32,24};
    s.streams[15]={64,4};
    kernel::W32(68,4096);
    Cmd multi=p.capture(nullptr);
    auto byte=ram[4096]++;
    v.reserve(v.capacity()+4096);
    p.play(multi);
    assert(p.out.buffer_count==2 && p.out.buffers[1].src[0]==byte);
    for (auto& x:p.replay_copies_) assert(!x.data);
    s.streams[15]={};
    p.play(p.capture(nullptr));
    assert(p.out.buffer_count==1 && !t_copies);
    std::printf("PASS %u FVF snapshots, rejection, replay and stream cleanup\n",cases);
    delete p.cur_; delete ref.cur_;
}
"""
if "--bench" in sys.argv:
    src=src.split("int main()")[0]
    q=g["q"]
    alloc=q[q.index("// grows without zeroing"):q.index("constexpr size_t kHeaderCount")]
    src=src.replace('struct Batch {',alloc+'struct Batch {').replace('std::vector<uint8_t> bytes;', 'std::vector<uint8_t, NoInit<uint8_t>> bytes;')
    a=src.index("    void play(Cmd c)")
    b=src.index("\n};",a)
    old=src[a:b].replace("void play(", "[[gnu::noinline]] void orig(")
    old=old.replace("auto& copies = replay_copies_;", "std::array<StreamCopy, 16> copies{};")
    old=old.replace("                    for (uint32_t m = mask; m; m &= m - 1)\n                        copies[size_t(std::countr_zero(m))] = {};", "")
    assert "replay_copies_" not in old
    src = src[:a]+old+"\n"+src[a:].replace("    void play(", "    [[gnu::noinline]] void play(")
    src+=r"""
#include <algorithm>
int main(){
 using Clock=std::chrono::steady_clock;
 Probe p; p.cur_=p.NewBatch();
 auto& s=p.state_;
 g_native_polygons=true;
 s.vs_handle=0x142;s.streams[0]={32,24};
 kernel::W32(36,1024);
 for(unsigned i=1024;i<sizeof(ram);i++)ram[i]=uint8_t(i*31);
 constexpr int N=128,R=450;
 auto& v=p.cur_->bytes;v.reserve(600000);
 uint16_t ix[N][128];
 std::vector<Cmd> cmds;cmds.reserve(N);
 for(int n:{16,64,128})for(int mode:{0,1,2}){
  for(int j=0;j<N;j++)for(int k=0;k<n;k++)ix[j][k]=(mode==2 ? 0 : j*n)+k;
  double times[4][7];uint64_t sums[2]{};
  for(int r=0;r<7;r++)for(int turn=0;turn<2;turn++){
   int fast=(turn+r)&1;
   double cap=0,use=0;
   for(int it=0;it<R;it++){
    cmds.clear();v.clear();p.previous_span_={};
    auto a=Clock::now();
    for(int j=0;j<N;j++){
     Cmd c{Op::Draw};c.a=6;c.b=j*n;c.c=n;
     if(mode){c.d=1;c.data=p.Put(ix[j],2*n);}
     bool ok=fast?p.CopyVertices(s,c):p.Baseline(s,c);
     assert(ok);cmds.push_back(c);
    }
    auto b=Clock::now();
    for(auto& c:cmds){
     if(fast)p.play(c);else p.orig(c);
     sums[fast]+=p.out.buffers[0].src[0]+p.out.vertex_count+unsigned(p.out.base_vertex);
    }
    auto d=Clock::now();
    cap+=std::chrono::duration<double,std::nano>(b-a).count();
    use+=std::chrono::duration<double,std::nano>(d-b).count();
   }
   times[fast][r]=cap/(N*R);times[fast+2][r]=use/(N*R);
  }
  for(auto& t:times)std::sort(t,t+7);
  assert(sums[0]&&sums[0]==sums[1]);
  printf("n %d mode %d old/new %.1f/%.1f ns capture %.1f/%.1f ns replay\n",n,mode,times[0][3],times[1][3],times[2][3],times[3][3]);fflush(stdout);
 }
 delete p.cur_;
}
"""

with tempfile.TemporaryDirectory(prefix="vertex06-") as tmp:
    exe = Path(tmp) / "probe.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-x", "c++", "-", "-o", str(exe)],
                   input=src.encode("ascii"), check=True)
    subprocess.run([exe], check=True, timeout=40)
