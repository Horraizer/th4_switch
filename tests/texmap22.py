"""Exercise the actual deko node cache, including both ways to retire a node."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import texmap22 as t

s = Path("work/switch/deko.cpp").read_text("ascii")
assert t.deko(s, str.replace) == s
for _, new in t.OPS:
    assert s.count(new) == 1
assert "Tex& tx = LookupTexture(key);\n    bool same = SameTexture(tx, d);" in s
assert s.count("if (thps::NeedsUpload(t, same,") == 1
for stale in [s + "textures_.clear();", s.replace("ForgetTexture(key);", "")]:
    try:
        t.deko(stale, str.replace)
    except ValueError:
        continue
    raise AssertionError("unchecked erase")
sweep = s[s.index("void DekoBackend::ReleaseOldTextures()"):s.index("void DekoBackend::ApplySettings()")]
cpp = r"""
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstdint>
#include <unordered_map>
struct Tex { uint64_t frame=0,img=0; };
struct Table {
    uint64_t presents_=0, retired=0;
    void Retire(uint64_t&){++retired;}
""" + t.TABLE + "\n" + t.HELPER + """
    void Fail(uint64_t key){
""" + t.OPS[2][1] + """
    }
""" + sweep.replace("DekoBackend::","") + r"""
    void check(){
        for(auto& n:texture_nodes_) if(n.value)
            assert(textures_.count(n.key) && n.value==&textures_.at(n.key));
    }
};
template<bool fast> double bench(Table& t,unsigned count,bool collision){
    uint64_t sum=0;
    auto start=std::chrono::steady_clock::now();
    for(unsigned i=0;i<1000000;i++){
        uint64_t key=(i*97u%count)*4096ull;
        if(collision) key|=key<<32;
        Tex& v=fast ? t.LookupTexture(key) : t.textures_[key];
        sum+=++v.img;
    }
    auto ns=std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-start);
    assert(sum);
    return ns.count()*1e-6;
}
int main(){
    Table t;
    assert(t.LookupTexture(0).img==0);
    uint64_t a=0x4000,b=a|(uint64_t(5)<<32),c=0x500000005ull;
    t.LookupTexture(a).img=77;
    t.LookupTexture(b).img=78;
    assert(t.LookupTexture(a).img==77);
    assert(t.LookupTexture(b).img==78);
    t.LookupTexture(0).img=1;
    t.LookupTexture(c).img=2;
    assert(&t.TextureSlot(c)==&t.TextureSlot(0));
    t.Fail(0);
    assert(t.TextureSlot(c).value==&t.textures_.at(c));
    t.Fail(c);
    assert(!t.TextureSlot(c).value && t.LookupTexture(c).img==0);
    t.LookupTexture(0).img=99;
    auto* p=&t.LookupTexture(b);
    for(unsigned i=1;i<=4096;i++) t.LookupTexture(i).frame=i%2 ? 0 : 600;
    t.textures_.rehash(32768);
    assert(t.LookupTexture(0).img==99);
    assert(p==&t.LookupTexture(b) && p->img==78);
    t.check();
    t.presents_=600; t.ReleaseOldTextures();
    assert(t.retired==0);
    t.presents_=660; t.ReleaseOldTextures();
    assert(t.retired==2052 && t.textures_.size()==2048);
    t.check();
    for(unsigned i=1;i<=4096;i++){
        auto& v=t.LookupTexture(i);
        assert(v.frame==(i%2 ? 0 : 600) && &v==&t.textures_.at(i));
        if(i%3==0) t.Fail(i);
    }
    t.check();
    puts("PASS palette, collisions, rehash, failed creation, sweep and address identity");
    for(unsigned n:{256u,4096u,2u}){
        bool c=n==2;
        for(int i=0;i<4;i++){
            double x=bench<false>(t,n,c),y=bench<true>(t,n,c);
            printf("%u entries, %.2f -> %.2f ns/lookup\n",n,x,y);
        }
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-tex22-") as tmp:
    exe = Path(tmp)/"nodes.exe"
    env = dict(os.environ, TMP=tmp, TMPDIR=tmp, TEMP=tmp)
    subprocess.run(["g++", "-std=c++20", "-O3", "-x", "c++", "-", "-o", exe],
                   input=cpp.encode("ascii"), check=True, env=env)
    subprocess.run([exe], cwd=tmp, check=True, timeout=30)
