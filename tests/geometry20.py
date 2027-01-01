"""Real GeometryStore differential and synthetic repeated-title capture benchmark."""
from pathlib import Path
import os
import sys
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import queue14
import geometry20 as patch

base = Path("tools/geometry08.h").read_text("ascii")
prepared = queue14.overlay(base, str.replace)
old = prepared.replace(patch.HELPER, "").replace(patch.FAST, patch.TEST)
now = patch.overlay(old, str.replace)
assert now != old and patch.overlay(now, str.replace) == now
assert prepared == now == Path("work/runtime/gpu/geometry08.h").read_text("ascii")
for bad in (old.replace(patch.TEST, ""), old.replace(patch.OLD, ""), old + patch.TEST, now.replace(patch.HELPER, ""),
            now.replace("indices ? 6u", "indices ? 2u")):
    try:
        patch.overlay(bad, str.replace)
    except ValueError:
        pass
    else:
        raise AssertionError("Changed anchor accepted")


def body(text, name):
    return text.replace("#pragma once", "").replace("namespace thps {",
        "namespace " + name + " { using thps::SnapshotEqual;")


cpp = r"""
#define NOMINMAX
#include <windows.h>
#include <cstdio>
#include <cassert>
#include <algorithm>
#include <chrono>
#include <vector>
""" + body(old, "prior") + body(now, "latest") + r"""
using U = unsigned;
using B = unsigned char;
using W = unsigned short;
using L = unsigned long long;
struct Span {
    U key, n, at;
    bool index;
};
static U key(U id, U n, bool ix){
    return (id << 19) ^ ((n | (ix ? 0x80000000u : 0u))*31u);
}
template<class Store,class Batch>
double measure(const std::vector<Span>& spans,const B* p,U rounds,L& sum) {
    Store s;
    Batch b;
    s.Enable();
    auto pass = [&](){
        L result=0;
        for(auto r:spans){
            U at=0;
            W lo=0,hi=0;
            bool ok=s.Capture(b,1,r.key,r.n,p+r.at,at,r.index?&lo:nullptr,r.index?&hi:nullptr);
            assert(ok);
            result+=at+lo+hi+b.view.data[at+r.n-1];
        }
        return result;
    };
    const auto expected=pass();
    auto t=std::chrono::steady_clock::now();
    for(U i=0;i<rounds;i++) sum+=pass();
    const auto ns=std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-t).count();
    assert(sum==expected*rounds && s.reused+s.index_reused==s.filled*rounds);
    return ns/(rounds*spans.size());
}
static void bench(U pairs,U bytes) {
    std::vector<Span> spans;
    U at=0;
    for(U i=0;i<pairs;i++) for(U j:{0u,1u}){
        U n=bytes==1 ? (j ? 108 : 960) : bytes ? bytes : j ? 6+2*(i*67%151) : 24*(6+i*31%99);
        spans.push_back({key(2*i+j,n,j),n,at+(i%4)*2,!!j});
        at+=n+8;
    }
    std::vector<B> src(at);
    for(U i=0;i<at;i++) src[i]=B(i*73+(i>>8));
    constexpr U runs=13;
    double times[2][runs], ratios[runs];
    U rounds=std::max(16u, 24000000u/at);
    for(U r=0;r<runs;r++) {
        L sum[2]{};
        for(U j=0;j<2;j++){
            U side=(r+j)&1;
            times[side][r]=side?
                measure<latest::GeometryStore,latest::GeometryBatch>(spans,src.data(),rounds,sum[1]):
                measure<prior::GeometryStore,prior::GeometryBatch>(spans,src.data(),rounds,sum[0]);
        }
        assert(sum[0]==sum[1] && sum[0]);
        ratios[r]=times[1][r]/times[0][r];
    }
    for(auto& row:times) std::sort(row,row+runs);
    std::sort(ratios,ratios+runs);
    printf("median ns/capture pairs=%u mode=%s bytes=%u old %.2f new %.2f paired ratio %.3f\n",
           pairs,bytes==1?"54ix40vb":bytes?"fixed":"mixed",bytes==1?1068:bytes,
           times[0][runs/2],times[1][runs/2],ratios[runs/2]);
}
static void verify() {
    prior::GeometryStore a;
    latest::GeometryStore b;
    prior::GeometryBatch x;
    latest::GeometryBatch y;
    U calls=0;
    auto check=[&](U k, U n, B* p, bool index, bool expected) {
        U u=~0u,v=u;
        W l=100,h=77,j=l,t=h;
        bool left=a.Capture(x,1,k,n,p,u,index?&l:nullptr,index?&h:nullptr);
        bool right=b.Capture(y,1,k,n,p,v,index?&j:nullptr,index?&t:nullptr);
        ++calls;
        assert(left==expected && right==left && u==v && l==j && h==t);
        assert(a.filled==b.filled && a.reused==b.reused && a.index_reused==b.index_reused);
        assert(x.view.size==y.view.size && x.view.generation==y.view.generation);
        if(!left) {
            assert(u==~0u && l==100 && h==77);
            return;
        }
        auto* old=x.Resolve(u,n);
        auto* now=y.Resolve(v,n);
        assert(!memcmp(old,p,n) && !memcmp(now,p,n));
    };
    B* raw=(B*)VirtualAlloc(nullptr,73728,MEM_RESERVE,PAGE_NOACCESS);
    assert(raw && VirtualAlloc(raw+4096,65536,MEM_COMMIT,PAGE_READWRITE));
    B* src=raw+4096;
    for(U i=0;i<65536;i++) src[i]=B(i*73+(i>>7));
    check(1,128,src,false,false);
    a.Enable();b.Enable();
    for(bool ix:{false,true}) {
        for(U n:{0u,4u,5u,7u,127u,65537u}) check(1,n,src,ix,false);
    }
    U id=0;
    auto window=[&](B* p, U n,bool ix){
        U k=key(++id,n,ix);
        check(k,n,p,ix,true);
        check(k,n,p,ix,true);
        auto corrupt=[&](U i){
            p[i]^=B(1u<<(i%8));
            check(k,n,p,ix,false);
            p[i]^=B(1u<<(i%8));
        };
        if(n<=640) for(U i=0;i<n;i++) corrupt(i);
        else for(U i:{0u,15u,127u,n/2,n-17,n-1}) corrupt(i);
        check(k,n,p,ix,true);
    };
    for(U n=6;n<=640;n++){
        if(!(n&1)) window(src+65536-n,n,true);
        if(n>=128) window(src+65536-n,n,false);
    }
    for(U n:{128u,129u,192u,227u,257u,383u,513u,1024u,65535u,65536u}){
        window(src,n,false);
        if(!(n&1)) window(src,n,true);
    }
    for(U i=0;i<16;i++){
        window(src+i,110,true);
        window(src+i,159,false);
    }
    // Distinct byte-identical mapping, then edits through its alias.
    std::vector<B> alias(src,src+1008);
    U k=key(++id,1008,false);
    check(k,1008,src,false,true);
    check(k,1008,alias.data(),false,true);
    alias[1007]++;
    check(k,1008,alias.data(),false,false);
    check(k,1008,src,false,true);
    // Same bucket and size, distinct addresses. The third must fall back.
    U first=key(++id,128,false);
    U inv=1;
    for(U i=0;i<5;i++) inv*=2-2654435761u*inv;
    U slot=(first^(128u*31u))*2654435761u;
    for(U i=0;i<3;i++) check(((slot+i)*inv)^(128u*31u),128,src,false,i<2);
    assert(!memcmp(x.view.data,y.view.data,x.view.size));
    x.Clear();y.Clear();
    assert(VirtualFree(raw,0,MEM_RELEASE));
    printf("PASS %u capture comparisons, guards, edits, aliases and collisions\n",calls);
}
template<class Store,class Batch>
void lifetime(){
    Store s;
    Batch first,later;
    s.Enable();
    std::vector<B> p(65536,7);
    U at=0;
    for(U i=0;i<64;i++)
        assert(s.Capture(first,10,key(i,65536,false),65536,p.data(),at) && at==65536*i);
    auto gen=first.view.generation;
    assert(s.Capture(later,15,key(0,65536,false),65536,p.data(),at));
    assert(!s.Capture(later,16,key(64,65536,false),65536,p.data(),at));
    std::fill(p.begin(),p.end(),9);
    s.Retire(10);
    assert(!s.Capture(later,17,key(0,65536,false),65536,p.data(),at));
    for(U i=0;i<64;i++) assert(first.Resolve(i*65536,65536)[i]==7);
    first.Clear();
    s.Retire(14);
    assert(!s.Capture(later,18,key(0,65536,false),65536,p.data(),at));
    assert(later.view.generation==gen && later.Resolve(0,65536)[65535]==7);
    later.Clear();
    s.Retire(15);
    assert(s.Capture(later,19,key(0,65536,false),65536,p.data(),at));
    assert(!at && later.view.generation!=gen && later.Resolve(0,65536)[65535]==9);
    later.Clear();
}
int main(int argc,char**){
    if(argc==2) {
        verify();
        lifetime<prior::GeometryStore,prior::GeometryBatch>();
        lifetime<latest::GeometryStore,latest::GeometryBatch>();
        puts("PASS full store, delayed resolve and guarded generation reuse");
        return 0;
    }
    for(U pairs:{48u,900u}) bench(pairs,0);
    bench(900,1); // geometry08 fixture of 54 indices and 40 vertices
    for(U n:{128u,1008u,1536u,8192u}) bench(96,n);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-geometry20-") as tmp:
    exe = Path(tmp, "compare.exe")
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    env.pop("THPS_VERIFY_STATIC", None)
    subprocess.run(["g++", "-std=c++20", "-O3", "-msse4.1", "-Iwork/runtime/gpu",
                    "-pipe", "-x", "c++", "-", "-o", str(exe)],
                   input=cpp.encode("ascii"), env=env, check=True)
    subprocess.run([exe, "verify"], env=dict(env, THPS_VERIFY_STATIC="1"), check=True, timeout=30)
    subprocess.run([exe], env=env, check=True, timeout=45)
