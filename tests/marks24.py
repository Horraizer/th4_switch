"""Compare actual TrackDraw resource events, collisions and batch transitions."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import marks24 as patch

path = "gpu/render_thread.cpp"
q = (Path("work/runtime") / path).read_text("ascii")
mem = Path("work/runtime/kernel/memory.cpp").read_text("ascii")
new = patch.runtime(path, q, str.replace)
old = patch.runtime(path, new, str.replace, reverse=True)
assert old != new and patch.runtime(path, old, str.replace) == patch.runtime(path, new, str.replace) == new
assert patch.runtime("other", old, str.replace) == old
for bad in (old.replace(patch.TAIL, ""), new.replace("s.palettes.data(), used_.data()", "nullptr, used_.data()")):
    assert bad not in (old, new)
    try:
        patch.runtime(path, bad, str.replace)
    except ValueError:
        continue
    raise AssertionError("Invalid binding group accepted")


def part(a, b, src=q):
    i = src.index(a)
    return src[i:src.index(b, i)]


def draw(src, name):
    body = part("    void TrackDraw(", "    // Only the command still", src)
    return body.replace("void TrackDraw(", "[[gnu::noinline]] void " + name + "(")


calls = part("    void Use(uint32_t header)", "    uint64_t Submit()")
calls = calls.replace("void Use(uint32_t header) {", """void Use(uint32_t header) {
        if constexpr(trace) events.push_back(header);""")
calls = calls.replace("void Written(const Surface& s) {", """void Written(const Surface& s) {
        if constexpr(trace) events.push_back(1ull<<32);""")
assert calls.count("events.push_back") == 2
cpp = r"""
#include "gpu/state.h"
#include <cassert>
#include <chrono>
#include <cstdio>
#include <unordered_map>
#include <unordered_set>
using namespace gpu;
using U=uint32_t;
namespace mem {
constexpr U kPhysicalSize=64u<<20, kContiguousBase=0x80000000;
""" + part("uint32_t VirtualFromPhysical(", "Stats Query()", mem) + r"""
}
constexpr size_t kBatchCommands=256;
template<bool trace> struct Probe {
    struct Batch { uint64_t id=0xfffffff0ull; std::vector<int> cmds; } batch,*cur_=&batch;
    bool compact_streams_=true, g_track_state=false;
    std::vector<uint64_t> events;
    void Submit(){
        if constexpr(trace) events.push_back(2ull<<32);
        ++batch.id; batch.cmds.clear();
    }
""" + part("    struct UseSlot {", "    // the title thread's per-draw") + part(
    "    std::array<uint32_t, 26> used_", "    std::unordered_set<uint64_t> logged_") + calls + draw(
    old, "before") + draw(new, "after") + r"""
};
static Probe<true> a,b;
void check(){
    State s;
    U h[16]={0,4};
    unsigned count=2;
    for(U i=8;count<10;i+=4)if(a.UseIndex(i)==a.UseIndex(4))h[count++]=i;
    for(U i=10;i<16;i++)h[i]=i*256;
    auto verify=[&]{
        a.batch.cmds.push_back(1); b.batch.cmds.push_back(1);
        a.before(s); b.after(s);
        assert(a.events==b.events && !a.events.empty());
        a.events.clear(); b.events.clear();
        assert(a.used_==b.used_ && a.used_batch_==b.used_batch_);
        assert(a.batch.id==b.batch.id && a.batch.cmds.size()==b.batch.cmds.size());
        assert(a.written_==b.written_ && a.last_written_==b.last_written_);
        assert(a.last_use_==b.last_use_);
        for(auto v:h){
            assert(a.LastUse(v)==b.LastUse(v));
            auto x=a.recent_uses_[a.UseIndex(v)], y=b.recent_uses_[b.UseIndex(v)];
            assert(x.key==y.key && x.second==y.second && x.batch==y.batch && x.other==y.other);
        }
    };
    for(U mask=0;mask<256;mask++){
        for(U j=0;j<4;j++){
            s.textures[j]=(mask&(1<<j))?h[2*j+1]:0;
            s.palettes[j]=(mask&(16<<j))?h[2*j+2]:0;
        }
        verify();verify();s.textures={};s.palettes={};verify();
    }
    for(U i=0;i<20000;i++){
        a.compact_streams_=b.compact_streams_=(i%7!=0);
        a.g_track_state=b.g_track_state=(i%11==0);
        s.textures[i%4]=h[(i/3)%16];
        s.palettes[(i/5)%4]=h[(i/13)%16];
        s.streams[0].vb=h[i%16];
        for(U j=1;j<16;j++)s.streams[j].vb=a.compact_streams_&&!a.g_track_state?0:h[(i+j)%16];
        s.rt.header=h[(i/17)%16]; s.zs.header=h[(i/19)%16];s.rt.data=8+i%4;
        if(i%3==0){a.Use(h[9]);b.Use(h[9]);}
        if(i%59==0){a.Submit();b.Submit();}
        if(i%43==0)a.batch.cmds.resize(255),b.batch.cmds.resize(255);
        verify();
    }
    assert(a.batch.id>0x100000000ull && !a.last_use_.empty());
    puts("PASS 256 mask transitions, 20000 mixed draws, Use order, collisions, targets, batches");
}
template<bool fast> double bench(int mode){
    Probe<false> p; State s;
    p.compact_streams_=mode!=5;
    s.rt.header=64;s.rt.data=32;s.zs.header=128;
    s.textures[0]=256;s.textures[1]=512;s.streams[0].vb=1024;
    if(mode==5)s.streams[15].vb=2048;
    constexpr U n=500000;
    auto start=std::chrono::steady_clock::now();
    for(U i=0;i<n;i++){
        if(mode)s.streams[0].vb=32*(100+i%31);
        if(mode>=2)s.textures[0]=32*(200+i%23);
        if(mode>=3)s.textures[1]=32*(300+i%23);
        if(mode==4)s.palettes[i%4]=32*(400+i%23);
        if(!(i%128))p.Submit();
        if constexpr(fast)p.after(s);else p.before(s);
    }
    auto d=std::chrono::steady_clock::now()-start;
    assert(p.LastUse(s.textures[0])==p.batch.id && p.LastUse(s.rt.header)==p.batch.id);
    assert(p.LastUse(s.streams[0].vb)==p.batch.id);
    return std::chrono::duration<double,std::nano>(d).count()/n;
}
int main(){
    check();
    for(int m=0;m<6;m++){
        double t[2][11];
        for(int k=0;k<11;k++)for(int j=0;j<2;j++){
            int side=(k+j)&1;
            t[side][k]=side?bench<true>(m):bench<false>(m);
        }
        for(auto& row:t)std::sort(row,row+11);
        printf("mode %d before %.2f after %.2f ns/draw\n",m,t[0][5],t[1][5]);
    }
}
"""
Path("build").mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(dir="build", prefix="marks24-") as tmp:
    root = Path(tmp).resolve()
    env = dict(os.environ, TMP=str(root), TEMP=str(root), TMPDIR=str(root))
    exe = root / "probe.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-pipe", "-Iwork/runtime", "-x", "c++", "-", "-o", exe],
                   input=cpp.encode("ascii"), check=True, env=env)
    out = subprocess.check_output([exe], text=True, timeout=30, env=env)
    assert out.startswith("PASS 256") and out.count("ns/draw") == 6
    print(out, end="")
