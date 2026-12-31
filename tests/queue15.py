"""Compile both workers, force queue races and time the actual synchronization."""
from pathlib import Path
import os, subprocess, sys, tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0,"tools")
import queue15 as patch
q=Path("work/runtime/gpu/render_thread.cpp").read_text("ascii")
assert q.count(patch.TAKE)==1
old=q.replace(*patch.change(q,True))
assert patch.runtime("gpu/render_thread.cpp",old,str.replace)==q

def part(a,b,src=q):
    i=src.index(a)
    return src[i:src.index(b,i)]

def loop(src):
    s=part("        for (;;) {\n            Batch* b;","    void Execute(",src).rstrip()
    assert s.endswith("}")
    return s[:-1]

cpp=r"""
#include "gpu/geometry08.h"
#include <algorithm>
#include <array>
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <deque>
#include <mutex>
#include <thread>
#include <type_traits>
namespace diag { bool Perf(){return false;} }
#define LOG_FIRST(...) ((void)0)
using Cmd=uint64_t;
struct Batch {
    thps::GeometryBatch geometry;
    uint64_t id;
    std::vector<Cmd> cmds;
    std::vector<uint8_t> bytes;
    std::vector<std::shared_ptr<uint64_t>> vs,ps;
};
thread_local bool held=false;
struct CountMutex {
    std::mutex m;
    unsigned locks=0;
    void lock(){assert(!held);m.lock();held=true;++locks;}
    void unlock(){assert(held);held=false;m.unlock();}
};
""" + part("using Clock =","// the recording's own timing") + part(
    "enum class WaitFor","enum class Op") + r"""
template<bool fast,bool check> struct Q {
    std::conditional_t<check,CountMutex,std::mutex> m_;
    std::conditional_t<check,std::condition_variable_any,std::condition_variable> cv_,done_cv_;
""" + part("    bool render_waiting_", "    std::condition_variable cv_") + r"""
    Batch* cur_=nullptr;
    std::vector<Batch*> free_;
    std::deque<Batch*> queue_;
    bool stop_=false,exited_=false;
    std::atomic<uint64_t> done_{0},entered{0},released{0},allow{~0ull};
    std::atomic<uint32_t> g_render_spin_us{0};
    std::atomic<uint64_t> g_perf_wait_ns{0},g_perf_wait_kind_ns[8]{},g_perf_waits{0};
    uint64_t next_id_=0,seen=0,sum=0,g_perf_render_ns=0;
    std::array<unsigned,16> previous_span_{};
    Q(){cur_=NewBatch();}
    ~Q(){
        assert(queue_.empty() && exited_ && !render_waiting_ && !first_completion_);
        assert(done_==next_id_-1 && free_.size()<=next_id_);
        for(auto* b:free_){
            assert(b->cmds.empty() && b->bytes.empty() && b->vs.empty() && b->ps.empty());
            assert(!b->geometry.view.data);
            delete b;
        }
        delete cur_;
    }
    void Execute(const Batch& b,const Cmd& c){
        if constexpr(check){
            assert(!held && c==++seen && c==b.id && done_==c-1);
            assert(thps::replay_geometry.data==b.bytes.data());
            assert(thps::replay_geometry.generation==c && b.bytes[0]==uint8_t(c));
            entered=c;
            while(allow<c) std::this_thread::yield();
        }
        sum+=c;
    }
    void push(unsigned i,unsigned n=1){
        assert(cur_->id==i);
        cur_->cmds.assign(n,i);
        if constexpr(check){
            cur_->bytes.push_back(uint8_t(i));
            cur_->geometry.view={cur_->bytes.data(),1,i};
            cur_->ps.emplace_back(new uint64_t(i),[this](uint64_t* p){
                assert(!held && !thps::replay_geometry.data && done_==*p-1);
                assert(released+1==*p);
                released=*p;delete p;
            });
        }
        assert(Submit()==i);
    }
    template<class F> void until(F f){
        for(;;){
            {std::lock_guard guard(m_);if(f())return;}
            std::this_thread::yield();
        }
    }
    void stop(){
        {std::lock_guard guard(m_);stop_=true;}
        cv_.notify_all();
    }
""" + part("    Batch* NewBatch() {","    // the draw's vertex spans") + part(
    "    uint64_t Submit()", "    void Run() {") + """
    void Run(){
#define __SWITCH__
        if constexpr(fast){
""" + loop(q) + """
        } else {
""" + loop(old) + r"""
        }
#undef __SWITCH__
    }
};
template<bool fast> unsigned drain(){
    Q<fast,true> q;
    for(unsigned i=1;i<=1000;i++)q.push(i);
    q.stop();
    auto start=q.m_.locks;
    q.Run();
    assert(q.seen==1000 && q.released==1000 && q.done_==1000);
    return q.m_.locks-start;
}
template<bool fast> void gates(unsigned spin){
    Q<fast,true> q; q.allow=0; q.g_render_spin_us=spin;
    std::thread worker([&]{q.Run();});
    q.until([&]{return q.render_waiting_;});
    q.push(1);
    q.until([&]{return q.entered==1;});
    q.push(2); q.push(3);
    std::thread late([&]{q.Wait(3,WaitFor::Fence,"late");assert(q.released>=3);});
    q.until([&]{return q.first_completion_==3;});
    q.done_cv_.notify_all();
    std::thread early([&]{q.Wait(1,WaitFor::Resource,"early");assert(q.released==1);});
    q.until([&]{return q.first_completion_==1;});
    assert(!q.done_ && !q.released);
    q.allow=1; early.join();
    q.until([&]{return q.entered==2 && q.first_completion_==3;});
    assert(q.done_==1);
    q.allow=3;late.join();
    q.until([&]{return q.render_waiting_;});
    q.allow=~0ull;
    for(unsigned i=4;i<=12000;i++){
        q.push(i);
        if(i%17==0)q.Wait(i,WaitFor::Frame,nullptr);
    }
    q.stop();worker.join();
    assert(q.seen==12000 && q.released==12000);
}
template<bool fast> double bench(unsigned width){
    Q<fast,false> q;
    constexpr unsigned N=12000;
    if(!width){
        for(unsigned i=1;i<=N;i++) q.push(i);
        q.stop();
        q.free_.reserve(N);
    }
    auto t=Clock::now();
    if(!width) q.Run();
    else {
        std::thread worker([&]{q.Run();});
        for(unsigned i=1;i<=N;i++){
            q.push(i,width);
            if(i%10==0 && i>10)q.Wait(i-10,WaitFor::Frame,nullptr);
        }
        q.stop();worker.join();
    }
    auto ns=Ns(t);
    assert(q.sum==uint64_t(N)*(N+1)/2*(width?width:1));
    return double(ns)/N;
}
int main(){
    auto a=drain<false>(),b=drain<true>();
    assert(a==2002 && b==1001);
    printf("PASS 1000 pending batches, worker mutex acquisitions %u -> %u\n",a,b);
    for(unsigned spin:{0u,4u}){ gates<false>(spin); gates<true>(spin); }
    puts("PASS FIFO, parked wake, cleanup before publication, ordered waits, spin and stop");
    for(unsigned width:{0u,256u}){
        double samples[2][9];
        for(int i=0;i<9;i++)for(int k=0;k<2;k++){
            int fast=(i+k)&1;
            samples[fast][i]=fast?bench<true>(width):bench<false>(width);
        }
        for(auto& row:samples)std::sort(row,row+9);
        printf("%s old %.1f new %.1f median ns/batch\n",width?"concurrent":"drain",
               samples[0][4],samples[1][4]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-queue15-") as tmp:
    env=dict(os.environ,TEMP=tmp,TMP=tmp,TMPDIR=tmp)
    exe=Path(tmp)/"queue.exe"
    subprocess.run(["g++","-std=c++20","-O2","-Iwork/runtime","-x","c++","-","-o",str(exe)],
                   input=cpp.encode("ascii"),check=True,env=env)
    subprocess.run([exe],cwd=tmp,env=env,check=True,timeout=60)
