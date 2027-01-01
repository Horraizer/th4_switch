"""Compare the prepared capture path with the exact pre-22 header."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import queue14
import capture22 as p

now = Path("work/runtime/gpu/geometry08.h").read_text("ascii")
assert queue14.overlay(Path("tools/geometry08.h").read_text("ascii"), str.replace) == now
old = now.replace(p.PACKED, p.PROBE).replace(p.EMPTY, p.PAD).replace(
    p.CHECK + "GeometryEqual20(", p.RECHECK + "GeometryEqual20(")
old = old.replace(p.TREE, p.BULK).replace(p.END, p.TAIL)
assert hashlib.sha256(old.encode("ascii")).hexdigest() == (
    "00ca5bc8cb4e115817e6c2bc16b8b42abbf103fe0587a4f9efb4087a1d90e264")


def apply(text):
    return p.lookup(p.bulk(text), str.replace)


assert apply(old) == apply(now) == now
for bad in (old + p.PROBE, old.replace(p.TAIL, ""), old.replace(p.PAD, p.EMPTY),
            now.replace(p.EMPTY, p.PAD),
            now.replace(p.PACKED, p.PROBE), now.replace("from, size, at;", "size, from, at;")):
    try:
        apply(bad)
    except ValueError:
        continue
    raise AssertionError("capture22 accepted a damaged anchor")

cpp = r"""
#include "geometry08.h"
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
""" + old.replace("#pragma once", "").replace("namespace thps {",
    "namespace prior { using thps::SnapshotEqual;") + r"""
using U = unsigned;
using W = unsigned short;
using B = unsigned char;
using L = unsigned long long;
struct Span { U key, n, pos; bool ix; };

static U addr(U bucket, U way, U n, bool ix) {
    U inv=1;
    for(U i=0;i<5;++i) inv*=2-2654435761u*inv;
    return ((bucket<<19)+way*inv)^((n|(ix?0x80000000u:0u))*31u);
}
static void verify() {
    prior::GeometryStore a;
    thps::GeometryStore b;
    prior::GeometryBatch x;
    thps::GeometryBatch y;
    a.Enable(); b.Enable();
    std::vector<B> p(65552);
    for(U i=0;i<p.size();++i) p[i]=B(i*19+(i>>9));
    U calls=0;
    auto test=[&](U k,U n,B* q,bool ix,bool expected){
        U u=~0u,v=u;
        W l=8,h=4,j=l,t=h;
        bool ok=a.Capture(x,7,k,n,q,u,ix?&l:nullptr,ix?&h:nullptr);
        bool fresh=b.Capture(y,7,k,n,q,v,ix?&j:nullptr,ix?&t:nullptr);
        assert(ok==expected && fresh==ok && u==v && l==j && h==t);
        assert(x.view.size==y.view.size && x.view.generation==y.view.generation);
        assert(a.filled==b.filled && a.reused==b.reused && a.index_reused==b.index_reused);
        if(ok) {
            assert(!memcmp(x.Resolve(u,n),q,n));
            assert(!memcmp(y.Resolve(v,n),q,n));
        } else assert(v==~0u && j==8 && t==4);
        ++calls;
    };
    U bucket=0;
    for(U n:{6u,16u,108u,128u,129u,224u,256u,383u,960u,2048u,65536u}) {
        for(bool ix:{false,true}){
            if(ix?(n&1):(n<128)) continue;
            for(U way:{0u,1u,2u}){
                U k=addr(bucket,way,n,ix);
                B* q=p.data()+way;
                test(k,n,q,ix,way<2);
                if(way==2) continue;
                std::vector<B> alias(q,q+n);
                test(k,n,alias.data(),ix,true);
                for(U i=0;i<n;i+=(n>2048?127:1)){
                    alias[i]^=0x80;
                    test(k,n,alias.data(),ix,false);
                    alias[i]^=0x80;
                }
                test(k,n,q,ix,true);
            }
            for(U way:{0u,1u,2u}) test(addr(bucket,way,n,ix),n,p.data()+way,ix,way<2);
            ++bucket;
        }
    }
    assert(!memcmp(x.view.data,y.view.data,x.view.size));
    x.Clear(); y.Clear();
    printf("PASS %u capture22 comparisons, both ways, mutations, aliases, fallback\n",calls);
}
template<class S,class Q>
double measure(const std::vector<Span>& spans,const B* src,U rounds,L& sum){
    S s; Q q; s.Enable();
    auto pass=[&](){
        L total=0;
        for(auto r:spans) {
            U at=0;
            W lo=0,hi=0;
            bool ok=s.Capture(q,1,r.key,r.n,src+r.pos,at,r.ix?&lo:nullptr,r.ix?&hi:nullptr);
            assert(ok);
            total+=at+lo+hi+q.view.data[at+r.n-1];
        }
        return total;
    };
    L expected=pass();
    auto start=std::chrono::steady_clock::now();
    for(U i=0;i<rounds;++i) sum+=pass();
    auto delta=std::chrono::steady_clock::now()-start;
    assert(sum==expected*rounds && s.reused+s.index_reused==s.filled*rounds);
    return std::chrono::duration<double,std::nano>(delta).count()/(rounds*spans.size());
}
static void bench(U fixed,U collide) {
    std::vector<Span> spans;
    U pos=0;
    for(U i=0;i<900;++i) for(U j:{0u,1u}){
        U n=fixed ? (fixed==1 ? (j?960:108) : fixed) : (j?24*(6+i*31%99):6+2*(i*67%151));
        U id=2*i+j, way=collide && i%7==2 && j;
        spans.push_back({addr(id-way,way,n,!j),n,pos+(i%4)*2,!j});
        pos+=n+8;
    }
    std::vector<B> src(pos);
    for(U i=0;i<pos;i++) src[i]=B(i*73+(i>>8));
    constexpr U runs=15;
    double t[2][runs],ratio[runs];
    for(U r=0;r<runs;++r){
        L sums[2]{};
        U rounds=32000000/pos;
        for(U j=0;j<2;j++){
            U side=(r+j)&1;
            t[side][r]=side?
                measure<thps::GeometryStore,thps::GeometryBatch>(spans,src.data(),rounds,sums[1]):
                measure<prior::GeometryStore,prior::GeometryBatch>(spans,src.data(),rounds,sums[0]);
        }
        assert(sums[0] && sums[0]==sums[1]);
        ratio[r]=t[1][r]/t[0][r];
    }
    for(auto& row:t) std::sort(row,row+runs);
    std::sort(ratio,ratio+runs);
    printf("median ns/capture %s collisions=%u %.2f -> %.2f paired %.3f\n",
           fixed==0?"mixed":fixed==1?"108+960":"128",collide,
           t[0][runs/2],t[1][runs/2],ratio[runs/2]);
}
int main(int argc,char**){
    if(argc>1) verify();
    else for(U mode:{0u,1u,128u}) for(U collide:{0u,1u}) bench(mode,collide);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-capture22-") as tmp:
    exe = Path(tmp, "capture22.exe")
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    env.pop("THPS_VERIFY_STATIC", None)
    subprocess.run(["g++", "-std=c++20", "-O3", "-msse4.1", "-pipe", "-Iwork/runtime/gpu",
                    "-x", "c++", "-", "-o", str(exe)], input=cpp.encode("ascii"), env=env, check=True)
    subprocess.run([exe, "verify"], env=dict(env, THPS_VERIFY_STATIC="1"), check=True, timeout=30)
    subprocess.run([exe], env=env, check=True, timeout=45)
