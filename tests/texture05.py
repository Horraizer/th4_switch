from pathlib import Path
import os, subprocess, tempfile

os.chdir(Path(__file__).resolve().parents[1])
s = Path("work/switch/deko.cpp").read_text("ascii")
h = Path("work/switch/gfx_common.h").read_text("ascii")

def part(src, a, b):
    i = src.index(a)
    return src[i:src.index(b, i)]

def fn(a):
    return part(s, a, "\n}") + "\n}\n"

cpp = r"""
#include "gpu/texture.h"
#include "gpu/shaders.h"
#include "render_cache.h"
#include <cassert>
#include <cstdio>
#include <optional>
#include <unordered_map>
#include <algorithm>
using namespace gpu;
namespace kernel {
unsigned cells[512]{};
void* HostPtr(unsigned a){return cells+a;}
}
constexpr unsigned kBgra=17;
using DkImageFormat=unsigned;
struct Image{unsigned desc=3;};
struct Target{};
struct StagePalette{unsigned colours[256]={},va=0; uint64_t hash=0;};
unsigned reads=0, sizes=0, samples=0, full=0, value=9, epoch=1;
void ReadStagePalette(const State&,int,const TextureDesc&,StagePalette& p){
    ++reads; p.va=4; p.hash=uint64_t(value)<<32; p.colours[0]=value;
}
uint32_t gpu::TotalSize(const TextureDesc& d){++sizes;return d.linear?d.pitch*d.height:d.width*d.height;}
uint64_t gpu::DirtyEpochNow(){return epoch;}
uint64_t gpu::DirtyEpoch(uint32_t){return epoch;}
struct Checks { void* get(){return nullptr;} } texture_checks_;
uint64_t TextureSig(void*,unsigned,unsigned n){++full;return value+n;}
uint64_t MemSigSampled(unsigned,unsigned n){++samples;return value+n;}
unsigned ShadowDepthKind(unsigned){return 1;}
""" + part(h,"template <class View, class Fmt>", "template <class Module>") + """
using DrawTextures=DrawTexturesT<unsigned,unsigned>;
struct Tex{
    thps::GuestWrites writes;
    uint32_t guest_size=0;
    TextureDesc d; Image img;
    unsigned fmt=7,levels=4;
    uint64_t frame=0,palette=0,sig=0,sampled=0;
    bool live=false;
};
uint64_t LockSig(Tex&,const TextureDesc&,unsigned,uint64_t){return 0;}
bool SameTexture(Tex& t,const TextureDesc& d){return t.live && t.d.width==d.width && t.d.format==d.format;}
struct DekoBackend{
""" + part(s,"    struct StageMemo {","    struct SamplerMemo {") + """
    std::unordered_map<uint64_t,Tex> textures_;
    Image* stage_img_[4]{};
    Image dummy_[3]{{99},{98},{97}};
    Target* draw_rt_=nullptr; Target* draw_ds_=nullptr;
    unsigned stage_memo_hits_=0, stage_memo_misses_=0, presents_=0, check_frames_=1;
    unsigned sig_bytes_=0,tex_uploads_=0,tex_upload_bytes_=0;
    TextureDesc d{};
    bool CreateTexture(Tex& tx,const TextureDesc& d,const FormatInfo&,uint64_t){
""" + part(s,"    tx = Tex{};", "    bool bc = fi.compressed;") + """
        tx.live=true;return true;
    }
    void UploadTexture(Tex&,const TextureDesc&,const FormatInfo&,const uint8_t*,const unsigned* p){
        if(p) assert(p[0]==value && !p[255]);
    }
    unsigned BindGuestTexture(const State&,int,const TextureDesc&,const FormatInfo&,DrawTextures&);
    unsigned BindTexture(const State& s,int i,DrawTextures& b){
        b.fmt[i]=kBgra; stage_img_[i]=nullptr;
        assert(s.textures[i]);
        if(s.textures[i]>=500){
            b.info[i].kind=s.textures[i]==500?kTex3D:kTexCube;
            b.info[i].shadow=1;
            return 0;
        }
        return BindGuestTexture(s,i,d,FormatInfo{},b);
    }
    bool BindStageTextures(const State&,DrawTextures&);
};
""" + fn("uint32_t DekoBackend::BindGuestTexture(") + fn("bool DekoBackend::BindStageTextures(") + """
void copy(unsigned pitch,unsigned row,unsigned src_rows,unsigned rows,unsigned md){
    std::vector<uint8_t> px(pitch*src_rows*md),dst(row*rows*md,77),ref=dst;
    for(unsigned i=0;i<px.size();++i)px[i]=uint8_t(i);
    struct {uint8_t* cpu;} u{dst.data()};
""" + part(s,"                if (pitch == row &&", "            }\n            DkImageView v;") + """
    for(unsigned z=0;z<md;++z)for(unsigned y=0;y<rows;++y)
        for(unsigned x=0;x<row;++x){
            unsigned i=(z*rows+y)*row+x;
            if(y>=src_rows)ref[i]=0;
            else if(x<pitch)ref[i]=px[(z*src_rows+y)*pitch+x];
        }
    assert(dst==ref);
}
int main(){
    DekoBackend t;
    State s{}; s.textures[0]=1;s.palettes[0]=8;
    t.d.width=64;t.d.height=64;t.d.pitch=128;t.d.format=12;
    auto draw=[&]{
        DrawTextures b;
        assert(t.BindStageTextures(s,b));
        for(int i=1;i<4;i++)assert(!t.stage_img_[i]&&b.fmt[i]==kBgra&&b.view[i]==99&&
            b.levels[i]==1&&!b.rt[i]&&b.k[i]==1&&!b.wide[i]&&!b.blur[i]&&!b.info[i].kind);
    };
    for(int i=0;i<60;++i){t.presents_=i;draw();draw();}
    assert(sizes==1&&full==60&&samples==0&&reads==0&&t.tex_uploads_==1&&t.sig_bytes_==60*4096);
    ++value;++epoch;draw();assert(t.tex_uploads_==2&&full==61);
    ++kernel::cells[4];draw();assert(t.stage_memo_misses_==62&&t.stage_memo_hits_==60&&t.empty_stages_==366&&full==61);
    ++t.presents_;t.d.linear=true;draw();assert(sizes==2&&t.tex_uploads_==3);
    ++t.presents_;t.d.linear=false;draw();assert(sizes==2&&t.tex_uploads_==4);
    ++t.presents_;t.d.width=32;draw();assert(sizes==3&&t.tex_uploads_==5);
    t.check_frames_=4;
    for(int i=64;i<72;++i){t.presents_=i;draw();}
    assert(samples==8&&full==66);
    ++t.presents_;t.d.format=11;draw();++value;draw();assert(reads==2&&t.tex_uploads_==7);
    for(unsigned j=0;j<4;++j){
        State alt{};
        for(unsigned h:{1u,0u,1u,500u,500u,501u,501u,0u}){
            alt.textures[j]=h;
            DrawTextures out;
            assert(t.BindStageTextures(alt,out));
            assert(out.view[j]==(h==500?98:h==501?97:h?3:99));
            assert(!out.info[j].shadow);
            assert(bool(t.stage_img_[j])==(h==1));
            if(!h)assert(!t.stage_memo_[j].valid);
        }
    }
    copy(64,64,16,16,3);copy(64,32,4,6,2);copy(16,32,3,3,1);
    puts("PASS size cache, epochs, header, P8, empty stages, mip copies");
}
"""
with tempfile.TemporaryDirectory(prefix="th4-tex05-") as tmp:
    exe=Path(tmp)/"test.exe"
    env=dict(os.environ,TMP=tmp,TEMP=tmp,TMPDIR=tmp)
    subprocess.run(["g++","-std=c++20","-O2","-Iwork/runtime","-Iwork/switch","-x","c++","-","-o",str(exe)],
                   input=cpp.encode("ascii"),env=env,check=True)
    subprocess.run([exe],cwd=tmp,check=True,timeout=15)
