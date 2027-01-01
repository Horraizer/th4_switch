"""Verify the real replay header cache against the 0.19 implementation."""
import os, subprocess, sys, tempfile
from pathlib import Path

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import queue20 as patch

path = "gpu/render_thread.cpp"
q = (Path("work/runtime") / path).read_text("ascii")
old = q
for a, b in patch.CHANGES:
    assert old.count(b) == 1
    old = old.replace(b, a)
assert patch.runtime(path, old, str.replace) == patch.runtime(path, q, str.replace) == q
assert patch.runtime("other", old, str.replace) == old
for a, b in patch.CHANGES:
    try:
        patch.runtime(path, old.replace(a, b), str.replace)
    except ValueError:
        continue
    raise AssertionError("Partial header overlay accepted")


def part(s, a, b):
    i = s.index(a)
    return s[i:s.index(b, i)]


def cache(s, name):
    return "struct " + name + " {\n" + part(
        s, "    uint32_t Scratch(", "    // A header as it is now.") + part(
        s, "    uint32_t Resolve(", "    // a field of the render thread") + part(
        s, "    uint32_t ring_ = 0;", "    // the title's thread") + "};\n"


cpp = r"""
#include <algorithm>
#include <array>
#include <cassert>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <memory>
#include <unordered_map>
#include <vector>
""" + part(q, "constexpr uint32_t kHeaderBytes", "// BREXTREME: a header in") + r"""
namespace kernel {
constexpr uint32_t base=0x200040;
unsigned bank;
uint8_t ring[2][kHeaderRing];
uint8_t* HostPtr(uint32_t at){
    assert(at-base<kHeaderRing);
    return ring[bank]+(at-base);
}
}
""" + cache(old, "Before") + cache(q, "After") + r"""
struct Rec { uint32_t key; uint8_t bytes[20]; };
static_assert(sizeof(Rec)==24);
std::array<uint32_t,8> clashes(){
    std::array<uint32_t,8> h{};
    size_t n=0;
    for(uint32_t i=64;n<h.size();i+=4)
        if(Before::RecentSlot(i)==Before::RecentSlot(64)) h[n++]=i;
    return h;
}
void verify(){
    Before a; After b;
    using namespace kernel;
    auto h=clashes();
    auto step=[&](Rec rec){
        uint8_t wire[25];
        std::memcpy(wire+1,&rec,24);
        bank=0; auto x=a.Resolve(wire+1);
        bank=1; auto y=b.Resolve(wire+1);
        assert(x==y && a.ring_pos_==b.ring_pos_);
        if(!rec.key || !a.ring_) assert(x==rec.key);
        else {
            assert(x-base<=kHeaderRing-20);
            for(auto& buf:ring) assert(!std::memcmp(buf+(x-base),rec.bytes,20));
        }
        return x;
    };
    Rec r{64,{1,2,3}};
    step(r);
    assert(!a.ring_pos_);
    a.ring_=b.ring_=base;
    step({});
    auto first=step(r);
    assert(step(r)==first);
    assert(step({h[1],{1,2,3}})!=first);
    assert(step(r)==first && b.headers_.empty());
    Rec extra{h[2],{9}};
    auto third=step(extra);
    assert(!b.headers_.empty() && step(r)==first);
    // Expire only the oldest resident. Promote a still-live overflow
    // snapshot, without changing its address or allocating ring space.
    a.ring_pos_=b.ring_pos_=kHeaderRing/2+32;
    assert(step(extra)==third && b.headers_.empty());
    auto live=step(r);
    assert(live!=first);
    assert(step({64+0x08000000u,{1,2,3}})!=live);
    assert(step(r)==live);
    for(auto& v:r.bytes){
        auto prior=step(r);
        v^=128;
        auto changed=step(r);
        assert(changed!=prior && step(r)==changed);
        for(auto key:h) if(key!=64) step({key,{9}});
        assert(step(r)==changed);
    }
    r.bytes[0]++;
    auto addr=step(r);
    auto made=a.ring_pos_;
    a.ring_pos_=b.ring_pos_=made+kHeaderRing/2-32;
    assert(step(r)==addr);
    a.ring_pos_=b.ring_pos_=made+kHeaderRing/2;
    assert(step(r)!=addr);
    uint8_t fill[68]{};
    a.ring_pos_=b.ring_pos_=(1ull<<32)+kHeaderRing-32;
    bank=0; auto x=a.Scratch(fill,sizeof fill);
    bank=1; auto y=b.Scratch(fill,sizeof fill);
    assert(x==base && x==y);
    assert(step(r)==base+96);
    auto saved=r;
    r.bytes[5]++;
    assert(step(saved)==base+96);
    assert(step(r)!=base+96);
    for(uint32_t i=0;i<120000;i++){
        uint32_t key=i%5?h[i%8]:64+32*(i%7001);
        step({key,{uint8_t(i),uint8_t(i>>9)}});
        if(!(i%4096)) assert(!std::memcmp(ring[0],ring[1],kHeaderRing));
    }
    assert(!std::memcmp(ring[0],ring[1],kHeaderRing));
    std::puts("PASS address, bytes, collisions, mutation, alias, lifetime, wrap, scratch, no ring");
}
template<class T> double bench(const std::vector<Rec>& rs,uint64_t& sum){
    auto obj=std::make_unique<T>();
    obj->ring_=kernel::base;
    sum=0;
    for(auto& r:rs) sum+=obj->Resolve((const uint8_t*)&r);
    constexpr unsigned loops=200;
    auto t=std::chrono::steady_clock::now();
    for(unsigned i=0;i<loops;i++)
        for(auto& r:rs) sum+=obj->Resolve((const uint8_t*)&r);
    auto dt=std::chrono::steady_clock::now()-t;
    sum+=obj->ring_pos_;
    return std::chrono::duration<double,std::nano>(dt).count()/(loops*rs.size());
}
int main(){
    verify();
    auto h=clashes();
    const char* names[]={"one","pair","sequential","scatter","eight","mutating"};
    for(int m=0;m<6;m++){
        std::vector<Rec> rs;
        uint32_t seed=1;
        for(uint32_t i=0;i<2048;i++){
            seed=1664525u*seed+1013904223u;
            uint32_t k=m==0?64:m==1?h[i%2]:m==2?64+32*i:
                       m==3?64+32*(seed>>12):m==4?h[i%8]:64+32*(i%64);
            rs.push_back({k,{uint8_t(k),uint8_t(m==5?i/64:0)}});
        }
        double ns[2][7];
        for(int j=0;j<7;j++){
            uint64_t a,b;
            for(int i=0;i<2;i++){
                bool fast=(i+j)&1;
                ns[fast][j]=fast?bench<After>(rs,b):bench<Before>(rs,a);
            }
            assert(a==b);
        }
        for(auto& row:ns) std::sort(row,row+7);
        printf("%s before %.2f after %.2f ns/resolve\n",names[m],ns[0][3],ns[1][3]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-queue20-") as tmp:
    env = dict(os.environ, TEMP=tmp, TMP=tmp, TMPDIR=tmp)
    exe = Path(tmp) / "check.exe"
    subprocess.run(["g++", "-std=c++20", "-O3", "-x", "c++", "-", "-o", str(exe)],
                   input=cpp.encode("ascii"), env=env, check=True)
    subprocess.run([exe], env=env, cwd=tmp, check=True, timeout=45)
