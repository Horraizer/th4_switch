"""Exercise the generated upload body against real DecodeLevel output."""
from pathlib import Path
import os, subprocess, tempfile

os.chdir(Path(__file__).resolve().parents[1])
s = Path("work/switch/deko.cpp").read_text("ascii")
r = Path("work/runtime/gpu/texture.cpp").read_text("ascii")

def part(src, start, stop):
    i = src.index(start)
    return src[i:src.index(stop, i)]

cpp = """
#include "gpu/texture.h"
#include <cassert>
#include <cstdio>
#include <cstring>
#include <bit>
namespace gpu {
""" + part(r, "const FormatInfo kUnknown", "std::mutex g_dirty_lock") + part(
    r, "const FormatInfo& Format(", "bool Describe(") + part(
    r, "uint32_t LevelSize(", "uint32_t LinearColorFormat(") + """
using Bytes = std::vector<uint8_t>;
struct Tex { struct { unsigned w,h,d; } img; unsigned levels; };
struct Upload { uint8_t* cpu{}; explicit operator bool() const { return cpu; } };
struct Fixture {
    struct Core { unsigned free; unsigned UploadFree() const {return free;} } core_;
    Bytes guest, storage;
    unsigned decodes=0, reserves=0, copies=0;
    bool stall=false, fail=false;
    void DecodeLevel(const TextureDesc& d,unsigned l,unsigned f,const uint8_t* p,
                     const uint32_t* c,Bytes& out,unsigned& pitch) {
        ++decodes;
        gpu::DecodeLevel(d,l,f,p,c,out,pitch);
    }
    Upload Reserve(unsigned n,unsigned a) {
        ++reserves;
        assert(a==256);
        if(stall) std::fill(guest.begin(),guest.end(),0x47);
        storage.assign(n+16,0xed);
        return {fail?nullptr:storage.data()};
    }
    void BeforeCopy(void*,void*) {}
""" + part(s,"void DekoBackend::UploadTexture(", "            DkImageView v;").replace(
    "DekoBackend::","") + """
            ++copies;
            assert(storage.size()==size_t(row)*rows*md+16);
            for(size_t i=storage.size()-16;i<storage.size();++i) assert(storage[i]==0xed);
            assert(offset+storage.size()-16<=expected.size());
            assert(!memcmp(storage.data(),expected.data()+offset,storage.size()-16));
            offset+=storage.size()-16;
        }
    }
    Bytes expected;
    size_t offset=0;
};
void check(unsigned fmt,unsigned w,unsigned h,unsigned depth,unsigned levels,bool cube,
           bool direct,unsigned space=1<<24,bool stall=false,bool fail=false,bool linear=false) {
    TextureDesc d{};
    d.format=fmt; d.width=w; d.height=h; d.depth=depth;
    d.cube=cube; d.levels=levels; d.linear=linear; d.pitch=w*4;
    auto& fi=Format(fmt);
    Tex tx{{w,h,depth},levels};
    if(fi.compressed) {tx.img.w=(w+3)&~3u; tx.img.h=(h+3)&~3u;}
    Fixture t{};
    t.core_.free=space; t.stall=stall; t.fail=fail;
    t.guest.resize(TotalSize(d));
    for(unsigned i=0;i<t.guest.size();++i) t.guest[i]=uint8_t(i*17+(i>>7));
    const unsigned count=levels*(cube?6:1);
    for(unsigned f=0;f<(cube?6u:1u);++f)
        for(unsigned l=0;l<levels;++l) {
            Bytes out; unsigned pitch;
            DecodeLevel(d,l,f,t.guest.data(),nullptr,out,pitch);
            t.expected.insert(t.expected.end(),out.begin(),out.end());
        }
    t.UploadTexture(tx,d,fi,t.guest.data(),nullptr);
    assert(t.decodes==(direct?0:count) && t.reserves==count);
    assert(t.copies==(fail?0:count) && t.offset==(fail?0:t.expected.size()));
}
}
int main(){
    using gpu::check;
    for(unsigned fmt:{12u,14u,15u}){
        check(fmt,512,256,1,10,false,true);
        check(fmt,2,2,1,1,false,false);
        check(fmt,16,16,1,5,true,false);
        check(fmt,16,8,4,5,false,false);
        check(fmt,8,8,1,1,false,false,4096,false,false,true);
        check(fmt,8,8,1,1,false,false,0,true);
        check(fmt,8,8,1,1,false,false,0,true,true);
    }
    check(12,4,4,1,1,false,true,263);
    check(12,4,4,1,1,false,false,262);
    check(6,16,8,1,5,false,false);
    puts("PASS DXT1/3/5 mip chains, padding, cubes, volumes, linear, ring, failure, BGRA");
}
"""
with tempfile.TemporaryDirectory(prefix="th4-files05-") as tmp:
    exe = Path(tmp)/"check.exe"
    env = dict(os.environ,TMP=tmp,TEMP=tmp,TMPDIR=tmp)
    subprocess.run(["g++","-std=c++20","-O2","-Iwork/runtime","-x","c++","-","-o",str(exe)],
                   input=cpp.encode("ascii"),env=env,check=True)
    subprocess.run([exe],cwd=tmp,check=True,timeout=15)
