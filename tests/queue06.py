"""Compare queue deltas with a full scan and exercise real Submit/Wait/Run."""
from pathlib import Path
import os, subprocess, tempfile

os.chdir(Path(__file__).resolve().parents[1])
q = Path("work/runtime/gpu/render_thread.cpp").read_text("ascii")
d = Path("work/runtime/xdk/d3d8.cpp").read_text("ascii")

def part(a, b, src=q):
    i = src.index(a)
    return src[i:src.index(b, i)]

cpp = r"""
#include "gpu/state.h"
#include <atomic>
#include <bit>
#include "gpu/geometry08.h"
#include <cassert>
#include <condition_variable>
#include <cstdio>
#include <cstring>
#include <deque>
#include <smmintrin.h>
#include <thread>
using namespace gpu;
State g_state;
namespace d3d { gpu::State& State() {return g_state;} }
using Args = std::array<uint32_t,3>;
#define HLE_FASTCALL(f,n) int f(Args a)
uint8_t buf[3072];
void* HostPtr(unsigned i) {return buf+i;}
""" + part("HLE_FASTCALL(D3DDevice_SetVertexShaderConstant1Fast,",
           "HLE_STDCALL(D3DDevice_LoadVertexShader,",d) + part(
    "struct Range {", "// the recording's own timing") + r"""
struct Scan {
    State sent_{};
    std::vector<Range> ranges_=StateRanges();
    struct Batch { std::vector<uint8_t> bytes; } b, *cur_=&b;
    bool audit_state_=true;
    mutable size_t audit_saved_=0, audit_checked_=0;
    static void RequireQuad(bool ok,const char*) {assert(ok);}
    struct QuadResources {uint8_t rec[240]{}; uint64_t epoch=0; bool feedback=false;} last_quad_;
""" + part("    bool previous_device_", "    void TrackDraw(") + part(
    "    bool MatchesQuad(", "    bool DrawLists(") + part(
    "    void Delta(", "    // what changed since") + r"""
    size_t send(const State& s,bool full) {
        b.bytes.clear();
        if(full) previous_device_=false;
        auto sent=reinterpret_cast<const uint8_t*>(&sent_);
        auto now=reinterpret_cast<const uint8_t*>(&s);
        size_t total=0;
""" + part("            VisitRanges(s, [&](size_t off, size_t len) {",
           "#ifndef __SWITCH__\n            if (audit_state_) for").replace(
               "if (len >= 256", "total+=len; if (len >= 256") + r"""
        return total;
    }
};
void checkState() {
    Scan fast,ref;
    auto check=[&](const State& s){
        bool same=fast.MatchesQuad(s,{});
        auto n=fast.send(s,false);
        ref.send(s,true);
        assert(same==ref.b.bytes.empty() && fast.b.bytes==ref.b.bytes);
        for(auto r:fast.ranges_)
            assert(!memcmp((char*)&s+r.off,(char*)&fast.sent_+r.off,r.len));
        CleanState();
        return n;
    };
    const size_t all=check(g_state), cold=check(g_state);
    for(unsigned i=0;i<2048;i++){
        TouchSimple(g_state,i);
        g_state.simple[i]++;
        assert(check(g_state)==cold+64);
    }
    for(unsigned i=0;i<192;i++) {
        memset(buf,i+1,sizeof(buf));
        D3DDevice_SetVertexShaderConstant1Fast({i,0,0});
        size_t expected=cold;
        for(size_t j=0;j<sizeof(g_state.vsc);j+=64)
            if(StateDirty(At(g_state,&g_state.vsc)+j,64)) expected+=64;
        // The last VSC registers share a dirty block with the next range.
        if(StateDirty(At(g_state,&g_state.psc),512)) expected+=512;
        assert(check(g_state)==expected);
        D3DDevice_SetVertexShaderConstant1({i,0,0});
        check(g_state);
        assert(fast.b.bytes.empty());
        memset(buf,i+3,sizeof(buf));
        D3DDevice_SetVertexShaderConstant4({i,0,0});
        check(g_state);
        memset(buf,i+5,sizeof(buf));
        D3DDevice_SetVertexShaderConstantNotInlineFast({i,0,(i%65)*4});
        check(g_state);
    }
    g_state.rs[92]++; g_state.tss[2][7]++; g_state.vs_handle++;
    assert(check(g_state)==cold);
    State other=g_state;
    other.vsc[191][1]=12;
    other.simple[90]++;
    assert(check(other)==all && check(g_state)==all);
    g_state=State{}; TouchAllState();
    assert(check(g_state)==all && check(g_state)==cold);
    // Exercise the compiled masks against a complete scan, including
    // adjacent dirty blocks, group boundaries and the partial last block.
    unsigned edges=0;
    auto* raw=reinterpret_cast<unsigned char*>(&g_state);
    for (const auto& r:fast.ranges_) {
        for(size_t j=0;j<r.len;++j) {
            size_t off=r.off+j;
            if(j && j+1<r.len && (off&63)!=0 && (off&63)!=63)continue;
            raw[off]^=0x40;
            if (r.off!=At(g_state,&g_state.rs) && r.off!=At(g_state,&g_state.index_buffer))
                TouchState(g_state,raw+off,1);
            check(g_state);
            ++edges;
        }
    }
    assert(edges>400);
    for(unsigned i=0;i<2000;++i) {
        for(unsigned k=0;k<7;++k) {
            auto& r=fast.ranges_[(i+3*k)%fast.ranges_.size()];
            size_t off=r.off+((i*2654435761u+17*k)%r.len);
            raw[off]^=0x10;
            TouchState(g_state,raw+off,1);
        }
        if(i%11==0)TouchAllState();
        check(g_state);
    }
    printf("PASS full wire/quad equivalence, 2048 simple writes, 192 VSC starts, %u edges and 2000 mixed sends\n",edges);
}
namespace diag {bool Perf(){return false;}}
#define LOG_FIRST(...) ((void)0)
using Cmd=uint64_t;
struct Batch {thps::GeometryBatch geometry;uint64_t id; std::vector<Cmd> cmds,bytes,vs,ps;};
struct Mutex {
    std::mutex m;
    unsigned locks=0;
    void lock(){m.lock(); ++locks;}
    void unlock(){m.unlock();}
};
""" + part("enum class WaitFor", "enum class Op") + r"""
struct Signal : std::condition_variable_any {
    std::atomic<unsigned> wakes{0};
    void notify_one(){++wakes; std::condition_variable_any::notify_one();}
    void notify_all(){++wakes; std::condition_variable_any::notify_all();}
};
struct Queue {
    Mutex m_;
""" + part("    bool render_waiting_", "    std::condition_variable cv_") + r"""
    Signal cv_,done_cv_;
    Batch* cur_=nullptr;
    std::vector<Batch*> free_;
    std::deque<Batch*> queue_;
    std::atomic<uint64_t> done_{0};
    std::atomic<uint32_t> g_render_spin_us{0};
    uint64_t next_id_=0,seen=0,g_perf_render_ns=0;
    std::atomic<uint64_t> g_perf_wait_ns{0},g_perf_wait_kind_ns[8]{},g_perf_waits{0};
    std::array<unsigned,16> previous_span_{};
    bool stop_=false,exited_=false;
    void Execute(const Batch& b,const Cmd& c){assert(c==b.id && c==++seen);}
""" + part("    Batch* NewBatch() {","    // the draw's vertex spans") + part(
    "    uint64_t Submit()", "    void Run() {") + """
    void Run(){
#define __SWITCH__
""" + part("        for (;;) {\n            Batch* b;", "    void Execute(") + r"""
#undef __SWITCH__
};
int main(){
    checkState();
    Queue q;
    q.cur_=q.NewBatch();
    auto push=[&](unsigned i){
        q.previous_span_[15]=9;
        q.cur_->cmds.push_back(i);
        assert(q.Submit()==i && q.cur_->id==i+1 && !q.previous_span_[15]);
    };
    unsigned before=q.m_.locks;
    push(1);
    assert(q.m_.locks-before==2);
    auto spare=new Batch{};
    q.free_.push_back(spare);
    before=q.m_.locks;
    push(2);
    assert(q.cur_==spare && q.m_.locks-before==1);
    assert(!q.cv_.wakes && !q.done_cv_.wakes);
    std::thread t([&]{q.Run();});
    auto asleep=[&]{
        for(;;) {
            {std::lock_guard lock(q.m_); if(q.render_waiting_)return;}
            std::this_thread::yield();
        }
    };
    asleep();
    assert(q.done_==2 && !q.done_cv_.wakes);
    for(unsigned i=3;i<=20000;i++) {
        if(i==10000) q.g_render_spin_us=3;
        push(i);
        if(!(i%31)) q.Wait(i,WaitFor::Fence,"fence");
    }
    q.cur_->cmds.push_back(20001);
    q.Wait(20001,WaitFor::Resource,"resource");
    assert(q.done_==20001);
    asleep();
    assert(q.cv_.wakes && q.cv_.wakes<20001 && q.done_cv_.wakes<20001);
    assert(!q.first_completion_ && q.done_cv_.wakes<=20000/31+1);
    printf("Signals for 20001 batches: ready %u, completed %u before stop\n",
           q.cv_.wakes.load(),q.done_cv_.wakes.load());
    unsigned prior=q.done_cv_.wakes;
    {std::lock_guard lock(q.m_); q.stop_=true;}
    q.cv_.notify_all();
    t.join();
    assert(q.exited_ && q.seen==20001 && q.queue_.empty());
    assert(q.done_cv_.wakes==prior+1 && !q.render_waiting_);
    for(auto* b:q.free_) delete b;
    delete q.cur_;
    puts("PASS empty/recycled locks 2/1, 20001 ordered batches, fence and current wait");

    // Enroll a later fence first. An earlier one must lower the threshold.
    Queue both;
    both.cur_=both.NewBatch();
    for(unsigned i=1;i<=64;++i){
        both.cur_->cmds.push_back(i);
        assert(both.Submit()==i);
    }
    auto registered=[&](unsigned id){
        for(;;) {
            {std::lock_guard lock(both.m_); if(both.first_completion_==id)return;}
            std::this_thread::yield();
        }
    };
    std::thread late([&]{both.Wait(64,WaitFor::Fence,"late");assert(both.done_>=64);});
    registered(64);
    both.done_cv_.notify_all(); // spurious wake before progress
    std::thread early([&]{both.Wait(1,WaitFor::Resource,"early");assert(both.done_>=1);});
    registered(1);
    std::thread worker([&]{both.Run();});
    late.join(); early.join();
    {std::lock_guard lock(both.m_);both.stop_=true;}
    both.cv_.notify_all();
    worker.join();
    assert(!both.first_completion_ && both.exited_ && both.seen==64);
    for(auto* b:both.free_)delete b;
    delete both.cur_;
    puts("PASS out-of-order wait targets, spurious wake and exit");
}
"""
with tempfile.TemporaryDirectory(prefix="th4-queue06-") as tmp:
    env = dict(os.environ,TMP=tmp,TEMP=tmp,TMPDIR=tmp)
    exe = Path(tmp)/"check.exe"
    subprocess.run(["g++","-std=c++20","-O2","-msse4.1","-Iwork/runtime","-x","c++","-","-o",str(exe)],
                   input=cpp.encode("ascii"),env=env,check=True)
    subprocess.run([exe],cwd=tmp,check=True,timeout=20)
