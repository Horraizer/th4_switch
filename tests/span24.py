"""Compare real command capture with the prior FVF calls and memory predicates."""
from pathlib import Path
import os
import runpy
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import span24 as patch

g = runpy.run_path("tests/geometry.py")
q = g["q"]
old = q.replace(patch.HELPER, "").replace(patch.AFTER, patch.BEFORE)
path = "gpu/render_thread.cpp"
assert old != q == patch.runtime(path, old, str.replace) == patch.runtime(path, q, str.replace)
for bad in (old + patch.BEFORE, old.replace(patch.ANCHOR, ""), q.replace(patch.HELPER, "")):
    try:
        patch.runtime(path, bad, str.replace)
    except ValueError:
        continue
    raise AssertionError("accepted partial span24")
memory = Path("work/runtime/kernel/memory.cpp").read_text("ascii")


def function(name):
    i = memory.index(name)
    return memory[i:memory.index("\n}", i) + 2]


src = g["probe"].split("int main()")[0]
prior = src[src.index("struct Probe {"):].replace(patch.HELPER, "").replace(patch.AFTER, patch.BEFORE)
assert "CaptureSpan24" not in prior
src += prior.replace("Probe", "Prior")
src = src.replace("static uint8_t ram[2 << 20];", "static uint8_t* ram;")
i = src.index("uint32_t VirtualFromPhysical(uint32_t a) {")
j = src.index("\n}", i)
check = next(x for x in memory.splitlines() if x.startswith("bool IsCommitted("))
src = src[:i] + "uint8_t g_committed[1<<20];\n" + function("static bool InPhysical(") + (
    "\n[[gnu::noinline]] " + function("uint32_t VirtualFromPhysical(") +
    "\n[[gnu::noinline]] " + check + src[j:])
# Production vertex and memory helpers are separate translation units.
src = src.replace("bool DrawFvfSpan(", "[[gnu::noinline]] bool DrawFvfSpan(")
src = src.replace("    bool CaptureGeometry(", "    [[gnu::noinline]] bool CaptureGeometry(")
src = "#define NOMINMAX\n#include <windows.h>\n" + src + r"""
#include <chrono>
#include <cstdio>
#include <algorithm>
using U=uint32_t;
template<class T> void init(T& p){
    p.cur_=p.NewBatch();
    p.cur_->bytes.reserve(65536);
    p.geometry_.Enable();
    p.state_.vs_handle=0x142;
    p.state_.streams[0]={32,24};
}
void verify(){
    Probe p;
    Prior r;
    init(p);init(r);
    uint16_t ids[8]={0,1,2,3,4,5,6,7};
    auto* bytes=ram+0x80001000;
    for(U i=0;i<1024;i++) bytes[i]=uint8_t(i*31);
    auto check=[&](U data,U prim,bool want){
        kernel::W32(36,data);
        Cmd x{Op::Draw},y{Op::Draw};
        x.a=y.a=prim; x.c=y.c=8;
        const auto* ip=reinterpret_cast<uint8_t*>(ids);
        assert(r.CaptureGeometry(r.state_,x,ip,true)==want);
        assert(p.CaptureGeometry(p.state_,y,ip,true)==want);
        assert(x.a==y.a && x.b==y.b && x.c==y.c && x.d==y.d && x.size==y.size && x.data==y.data);
        assert(x.limits.lo==y.limits.lo && x.limits.hi==y.limits.hi);
        assert(p.cur_->bytes==r.cur_->bytes);
        const auto& a=p.cur_->geometry.view;
        const auto& b=r.cur_->geometry.view;
        assert(a.size==b.size && !std::memcmp(a.data,b.data,a.size));
        assert(p.geometry_.filled==r.geometry_.filled && p.geometry_.reused==r.geometry_.reused);
        return y;
    };
    Cmd saved=check(4096,6,true);
    assert(saved.a & Cmd::kInlineSpan);
    check(0x80001000,6,true);
    bytes[191]^=1;
    auto dirty=check(4096,6,true);
    assert(!(dirty.a & Cmd::kInlineSpan));
    ids[2]=5;check(4096,6,true);
    ids[2]=2;check(8192,6,true);
    check(0x84000000u-192,6,true);
    check(0x84000000u-191,6,false);
    check(0xfffffff0u,6,false);
    for(U alias:{0x08001000u,0xf0001000u})check(alias,6,true);
    mem::g_committed[0x40000]=1;
    check(0x40000000u,6,true);
    check(0x40000fffu,6,false);
    mem::g_committed[0x40000]=0;
    check(0x40000000u,6,false);
    for(U prim:{0u,11u,~0u})check(4096,prim,false);
    p.state_.base_vertex=r.state_.base_vertex=~0u;
    check(4096,6,true);
    p.state_.base_vertex=r.state_.base_vertex=0;
    for(U stride:{0u,16u,24u,32u}){
        p.state_.streams[0].stride=r.state_.streams[0].stride=stride;
        check(4096,10,true);
    }
    p.state_.streams[0].vb=r.state_.streams[0].vb=0;
    check(4096,6,false);
    delete p.cur_; delete r.cur_;
    puts("PASS physical edges, mirrors, commitment changes, edits, offsets, fallback");
}
template<class T> double bench(T& p,U n,uint64_t& sum){
    init(p);
    uint16_t ids[64];
    for(U i=0;i<n;++i)ids[i]=i;
    kernel::W32(36,4096);
    constexpr U rounds=300000;
    auto start=std::chrono::steady_clock::now();
    for(U i=0;i<rounds;++i){
        Cmd c{Op::Draw}; c.a=6;c.c=n;
        assert(p.CaptureGeometry(p.state_,c,(uint8_t*)ids,true));
        sum+=c.size+c.d+c.b;
    }
    auto t=std::chrono::steady_clock::now()-start;
    assert(p.geometry_.reused==uint64_t(rounds-1)*n*24);
    delete p.cur_;
    return std::chrono::duration<double,std::nano>(t).count()/rounds;
}
int main(){
    ram=(uint8_t*)VirtualAlloc(nullptr,1ull<<32,MEM_RESERVE,PAGE_NOACCESS);
    assert(ram);
    for(U at:{0u,0x80000000u,0x83fff000u,0x40000000u})
        assert(VirtualAlloc(ram+at,16384,MEM_COMMIT,PAGE_READWRITE));
    kernel::g_base=ram;
    verify();
    for(U n:{8u,32u,54u}){
        double t[2][11],ratio[11];
        for(U i=0;i<11;i++){
            uint64_t a=0,b=0;
            Prior r;Probe p;
            if(i&1)t[0][i]=bench(r,n,a);
            t[1][i]=bench(p,n,b);
            if(!(i&1))t[0][i]=bench(r,n,a);
            assert(a && a==b);ratio[i]=t[1][i]/t[0][i];
        }
        for(auto& row:t)std::sort(row,row+11);
        std::sort(ratio,ratio+11);
        printf("%u indices ns/capture %.2f -> %.2f paired %.3f\n",n,t[0][5],t[1][5],ratio[5]);
    }
    assert(VirtualFree(ram,0,MEM_RELEASE));
}
"""
with tempfile.TemporaryDirectory(prefix="span24-") as tmp:
    exe = Path(tmp, "probe.exe")
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    env.pop("THPS_VERIFY_STATIC", None)
    subprocess.run(["g++", "-std=c++20", "-O3", "-fno-strict-aliasing", "-Iwork/runtime",
                    "-x", "c++", "-", "-o", exe], input=src.encode("ascii"), env=env, check=True)
    subprocess.run([exe], env=env, check=True, timeout=30)
