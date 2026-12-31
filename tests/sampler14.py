"""Stress the actual sampler cache with poisoned inputs, collisions and rollovers."""
from pathlib import Path
import os
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
s = Path("work/switch/deko.cpp").read_text("ascii")


def part(a, b):
    i = s.index(a)
    return s[i:s.index(b, i)]


assert "out of sampler descriptors" not in s
assert s.count("SamplerSlot(") == 5
assert s.count("ReserveDrawSamplers();") == 2
assert "if (core_.config().sampler_descriptors < 6) return false;" in s
draw = part("    ReserveDrawSamplers();", "    const bool set_vc")
assert draw.index("StageSampler(") < draw.index("Barrier();")
assert "if (need_full_ || desc_dirty_) Hazard(true);" in s
assert "desc_dirty_ ? DkInvalidateFlags_Descriptors" in s
assert "linear_ = SamplerSlot(sc);" in s and "point_ = SamplerSlot(sc);" in s
assert "if (m.valid && m.levels == levels" in s
cpp = r"""
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <unordered_map>
using DkGpuAddr = uint64_t;
struct DkSamplerDescriptor { std::array<uint32_t,8> words; };
struct DkSampler {
    uint32_t mode;
    uint32_t poison;
    uint32_t last;
};
void dkSamplerDescriptorInitialize(DkSamplerDescriptor* d,const DkSampler* s) {
    // Simulate two unencoded low bits and a field at the very end.
    d->words[0] = s->mode >> 2;
    d->words[7] = s->last;
}
static unsigned Hash(const void* p, size_t) {
    return *static_cast<const uint32_t*>(p) & 7; // force collisions
}
struct Core {
    bool active = false;
    uint32_t sampler_descriptors;
    Core& config() {return *this;}
    DkGpuAddr SamplerDescriptors() {return 4096;}
    bool WorkOpen(){return active;}
};
struct DekoBackend {
    Core core_;
    bool desc_dirty_ = false;
    unsigned barriers = 0, writes = 0, begins = 0, invalidations = 0;
    struct { void Reset() {} } dynamic_;
    struct Memo {bool valid = false;} sampler_memo_[4][2][8];
    DkSamplerDescriptor gpu[1024]{};
    unsigned written[1024]{};
    unsigned Cb(){assert(core_.active);return 1;}
    void Hazard(bool full){assert(full && core_.active);++barriers;}
    void BeginWork(){core_.active = true; ++begins;}
    void dkCmdBufPushData(unsigned,DkGpuAddr a,const DkSamplerDescriptor* d,unsigned n){
        assert(n==32 && a>=4096 && (a-4096)%32==0);
        unsigned i=(a-4096)/32;
        assert(i<core_.sampler_descriptors);
        if(written[i])assert(i>=2 && written[i]<=barriers);
        written[i]=barriers+1; gpu[i]=*d; ++writes;
    }
    uint32_t SamplerSlot(const DkSampler&);
""" + part("    using SamplerKey =", "    uint32_t next_sampler_") + r"""
    uint32_t next_sampler_ = 0;
};
""" + part("uint32_t DekoBackend::SamplerSlot(", "// gone once the GPU") + r"""
static void run(unsigned cap) {
    DekoBackend b;
    b.core_.sampler_descriptors = cap;
    assert(b.SamplerSlot({0,0,0})==0);
    assert(b.SamplerSlot({4,0,0})==1);
    assert(b.begins==1);
    b.ReserveDrawSamplers();
    for(unsigned i=0;i<44145;++i)
        assert(b.SamplerSlot({8+(i&3),i,7})==2);
    assert(b.writes==3 && b.samplers_.size()==3);
    for(unsigned i=0;i<5000;++i){
        b.desc_dirty_=false;
        const auto prior=b.barriers;
        for(auto& group:b.sampler_memo_)for(auto& column:group)for(auto& m:column)m.valid=true;
        b.core_.active=(i%3)!=0;
        b.ReserveDrawSamplers();
        for(auto& group:b.sampler_memo_)for(auto& column:group)for(auto& m:column)
            assert(m.valid==(b.barriers==prior));
        uint32_t slots[4]{};
        for(unsigned j=0;j<4;++j){
            slots[j]=b.SamplerSlot({4*(i+10),i^j,j});
            assert(slots[j]>=2 && slots[j]<cap);
            assert(b.SamplerSlot({4*(i+10)+1,i,j})==slots[j]);
        }
        assert(b.desc_dirty_ && b.samplers_.size()<=cap);
        for(unsigned j=0;j<4;++j){
            auto& w=b.gpu[slots[j]].words;
            assert(w.front()==i+10 && w.back()==j);
        }
        assert(b.SamplerSlot({0,i,0})==0 && b.SamplerSlot({4,i,0})==1);
        assert(b.gpu[0].words[0]==0 && b.gpu[1].words[0]==1);
    }
    assert(b.sampler_rolls_ && b.barriers==b.sampler_rolls_ && b.writes==20003);
}
int main(){
    for(auto n:{6,7,9,17,1024})run(n);
    puts("PASS sampler aliases, 44145 repeats, 100000 new stage descriptors, collisions, barriers, pinned slots");
}
"""
with tempfile.TemporaryDirectory(prefix="sampler14-") as tmp:
    exe = Path(tmp) / "probe.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-x", "c++", "-", "-o", exe],
                   input=cpp.encode("ascii"), check=True)
    subprocess.run([exe], check=True, timeout=25)
