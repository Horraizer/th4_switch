"""Paired producer capture and replay with identical live index pointers."""
from hashlib import sha256
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import mesh25 as patch

g = runpy.run_path("tests/geometry.py")
now = g["q"]
old = patch.original(now)
path = "gpu/render_thread.cpp"
assert old != now == patch.runtime(path, old, str.replace) == patch.runtime(path, now, str.replace)
start = old.index(patch.ENTRY)
assert sha256(old[start:old.index("    uint32_t Put(", start)].encode("ascii")).hexdigest() == (
    "20ea6f970a4c0afc05c5308baea886a7aa9b2dd66a26b6377a0bfce41ae7f1b7")
for bad in (now.replace(patch.HELPERS, ""), old + patch.ENTRY, old.replace(patch.INDEX, ""),
            now.replace("SaveVertices25(sp, src, saved)", patch.VERTEX + "saved)")):
    try:
        patch.runtime(path, bad, str.replace)
    except ValueError:
        continue
    raise AssertionError("Accepted partial mesh25")

src = g["probe"].split("int main()")[0]
prior = patch.original(src[src.index("struct Probe {"):])
assert "SaveIndices25" not in prior and old[start:old.index("    uint32_t Put(", start)] in prior
src += prior.replace("Probe", "Prior")
src = src.replace("    bool CaptureGeometry(", "    [[gnu::noinline]] bool CaptureGeometry(")
src = src.replace("uint32_t VirtualFromPhysical(uint32_t a)", "[[gnu::noinline]] uint32_t VirtualFromPhysical(uint32_t a)")
src += r"""
#include <chrono>
#include <cstdio>
#include <algorithm>
using U=uint32_t;
template<class T> void init(T& p,bool enabled=true){
    p.cur_=p.NewBatch();
    p.cur_->bytes.reserve(65536);
    if(enabled)p.geometry_.Enable();
    p.state_.vs_handle=0x142;
    p.state_.streams[0]={32,24};
}
static void check(bool enabled){
    Prior a; Probe b;
    init(a,enabled);init(b,enabled);
    kernel::W32(36,1024);
    auto* bytes=ram+1024;
    for(U i=0;i<4096;i++)bytes[i]=uint8_t(i*73);
    std::vector<uint16_t> ids(32769);
    for(U j=0;j<ids.size();j++) ids[j]=j%40;
    auto both=[&](U n,bool copy,bool vb){
        Cmd x{Op::Draw},y{Op::Draw};x.a=y.a=6;x.c=y.c=n;
        a.state_.streams[0].vb=b.state_.streams[0].vb=vb?32:0;
        auto* ip=reinterpret_cast<uint8_t*>(ids.data());
        bool ok=a.CaptureGeometry(a.state_,x,ip,copy);
        assert(ok==b.CaptureGeometry(b.state_,y,ip,copy) && ok==(n && copy && vb));
        assert(x.a==y.a && x.b==y.b && x.c==y.c && x.d==y.d && x.data==y.data && x.size==y.size);
        assert(x.limits.lo==y.limits.lo && x.limits.hi==y.limits.hi);
        assert(a.geometry_.reused==b.geometry_.reused && a.geometry_.filled==b.geometry_.filled);
        assert(a.geometry_.index_reused==b.geometry_.index_reused && a.cur_->bytes==b.cur_->bytes);
        const auto& r=a.cur_->geometry.view; const auto& s=b.cur_->geometry.view;
        assert(r.size==s.size && (!r.size || !std::memcmp(r.data,s.data,r.size)));
        return x;
    };
    Cmd first=both(54,true,true);
    Cmd repeat=both(54,true,true);
    if(enabled)assert(repeat.d>1 && a.geometry_.reused==960 && a.geometry_.index_reused==108);
    bytes[959]^=1;
    Cmd changed=both(54,true,true);
    assert(!(changed.a & Cmd::kInlineSpan));
    ids[53]=39;
    assert(both(54,true,true).d==1);
    bytes[959]^=1;ids[53]=13;
    both(54,true,true);
    kernel::W32(36,2048);
    both(54,true,true);
    for(U n:{0u,1u,2u,3u,32768u,32769u})both(n,true,true);
    both(54,false,true);both(54,true,false);
    // Mutate the guest again after vector growth, before delayed replay.
    bytes[959]^=2;ids[2]=30;
    for(auto c:{first,repeat,changed}){
        a.play(c);b.play(c);
        const auto& u=a.out.buffers[0];const auto& v=b.out.buffers[0];
        assert(u.bytes==960 && u.bytes==v.bytes && !std::memcmp(u.src,v.src,u.bytes));
        assert(v.src[959]==uint8_t((959*73)^(c.size==changed.size?1:0)));
        assert(!std::memcmp(a.out.index_src,b.out.index_src,108));
    }
    delete a.cur_;delete b.cur_;
}
struct Indices {uint16_t id[54];};
template<class T> double measure(T& p,const std::vector<Indices>& ix,bool dynamic,uint64_t& sum){
    init(p);
    U frames=std::max(64u,200000u/U(ix.size()));
    auto start=std::chrono::steady_clock::now();
    for(U f=0;f<frames;f++){
        p.cur_->bytes.clear();p.previous_span_={};
        for(U j=0;j<ix.size();j++){
            kernel::W32(36,1024+j*1024);
            Cmd c{Op::Draw};c.a=6;c.c=54;
            auto* ip=reinterpret_cast<const uint8_t*>(ix[j].id);
            if(dynamic && j%4==0)ram[1024+j*1024+959]=uint8_t(f);
            assert(p.CaptureGeometry(p.state_,c,ip,true));
            sum+=c.size+c.d+c.limits.hi;
        }
    }
    auto t=std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-start).count();
    assert(p.geometry_.reused && p.geometry_.index_reused);
    delete p.cur_;
    return t/(frames*ix.size());
}
int main(){
    g_native_polygons=true;
    check(false);check(true);
    puts("PASS mesh25 capture, late edits, fallback, limits, metadata and replay");
    for(U n:{1u,128u,1466u})for(bool dynamic:{false,true}){
        if(dynamic && n==1)continue;
        std::vector<Indices> ix(n);
        for(auto& row:ix)for(U i=0;i<54;i++)row.id[i]=(7*i)%40;
        double t[2][13],ratio[13];
        for(U run=0;run<13;run++){
            uint64_t sums[2]{};
            for(U j=0;j<2;j++){
                Prior a; Probe b;
                U k=(j+run)&1;
                t[k][run]=k?measure(b,ix,dynamic,sums[1]):measure(a,ix,dynamic,sums[0]);
            }
            assert(sums[0] && sums[0]==sums[1]);
            ratio[run]=t[1][run]/t[0][run];
        }
        for(auto& row:t)std::sort(row,row+13);
        std::sort(ratio,ratio+13);
        printf("%u meshes edits=%u ns/capture %.2f -> %.2f paired %.3f\n",n,unsigned(dynamic),
               t[0][6],t[1][6],ratio[6]);
    }
}
"""
with tempfile.TemporaryDirectory(prefix="mesh25-") as tmp:
    exe = Path(tmp, "probe.exe")
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    env.pop("THPS_VERIFY_STATIC", None)
    subprocess.run(["g++", "-std=c++20", "-O3", "-fno-strict-aliasing", "-Iwork/runtime",
                    "-x", "c++", "-", "-o", exe], input=src.encode("ascii"), env=env, check=True)
    subprocess.run([exe], env=env, check=True, timeout=45)
