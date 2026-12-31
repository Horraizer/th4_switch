"""A finished wait can be reused only on the same empty, unfenced batch."""
from pathlib import Path
import os, subprocess, tempfile

os.chdir(Path(__file__).resolve().parents[1])
s = Path("work/runtime/gpu/render_thread.cpp").read_text("ascii")


def part(a,b):
    i=s.index(a)
    return s[i:s.index(b,i)]


cpp=r"""
#include <cassert>
#include <cstdlib>
#include <cstdio>
#include <vector>
#include <cstdint>
""" + part("enum class WaitFor", "struct Cmd {") + r"""
struct Cmd {Op op;};
struct Batch {uint64_t id=1; std::vector<Cmd> cmds;};
struct Probe {
    Batch b{},*cur_=&b;
    uint64_t done=0, submissions=0, waits=0, last_present_=0;
    uint64_t Submit(){
        ++submissions;
        cur_->cmds.clear();
        return cur_->id++;
    }
    void Wait(uint64_t id,WaitFor kind,const char*){
        assert(kind==WaitFor::Flush && id>done && id+1==cur_->id);
        done=id; ++waits;
    }
""" + part("    unsigned scratch_saved_ = ","    void SetGamma(").replace(" override","") + part(
    "    uint32_t Fence() override", "    bool FencePending(").replace(" override","") + r"""
};
int main(){
    for (unsigned i=0;i<=unsigned(Op::GetReport);i++)
        for (unsigned j=0;j<=unsigned(Op::GetReport);j++) {
            Probe t;
            t.last_present_=3;
            t.cur_->id=4;
            t.b.cmds={{Op(i)},{Op(j)}};
            t.FlushProjectionScratch();
            if (Op(i)==Op::State && Op(j)==Op::Clear) {
                assert(t.scratch_saved_==1 && !t.waits && t.b.cmds.size()==2);
                const auto fence=t.Fence();
                t.FlushProjectionScratch();
                assert(fence==t.done);
            }
            assert(t.waits==1 && t.scratch_kept_==1);
        }
    for (unsigned i=0;i<4;i++) {
        Probe t;
        t.last_present_=i==0?0:3;
        t.cur_->id=t.last_present_+1+(i==1);
        t.b.cmds={{Op::State},{Op::Clear}};
        if (i==2) t.b.cmds.push_back({Op::Draw});
        if (i==3) t.b.cmds.clear();
        t.FlushProjectionScratch();
        assert(t.waits==1 && !t.scratch_saved_);
    }
    Probe p;
    p.Flush();
    assert(p.waits==1 && p.done==1 && p.submissions==1);
    for(unsigned i=0;i<10000;i++) p.Flush();
    assert(p.waits==1 && p.submissions==1 && p.idle_repeats_==10000);
    uint32_t fence=p.Fence();
    assert(fence>p.done);
    p.Flush(); p.Flush();
    assert(fence==p.done && p.waits==2 && p.submissions==2);
    for(unsigned i=0;i<=unsigned(Op::GetReport);i++){
        uint64_t w=p.waits;
        p.cur_->cmds.push_back({Op(i)});
        p.Flush(); p.Flush();
        assert(p.waits==w+1);
        p.cur_->cmds.push_back({Op(i)});
        p.Submit();
        p.Flush(); p.Flush();
        assert(p.waits==w+2 && p.done+1==p.cur_->id);
        fence=p.Fence();
        p.Flush();
        assert(p.waits==w+3 && p.done==fence);
    }
    assert(p.waits==p.idle_waits_);
    puts("PASS idle: first wait, 10000 empty repeats, all ops, intervening submits and exposed fences");
}
"""
with tempfile.TemporaryDirectory(prefix="idle15-") as d:
    exe=Path(d)/"probe.exe"
    subprocess.run(["g++","-std=c++20","-O2","-x","c++","-","-o",exe],input=cpp.encode("ascii"),check=True)
    env=dict(os.environ)
    env.pop("THPS_REFERENCE_REVERT",None)
    subprocess.run([exe],check=True,timeout=10,env=env)
