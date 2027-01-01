"""Compare real FVF command capture and replay with the previous separate packet."""
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import packet23

g = runpy.run_path("tests/geometry.py")
src = g["probe"].split("int main()")[0]
before = src[src.index("struct Probe {"):]
for old, new in packet23.OPS[:3]:
    assert new in src
    before = before.replace(new, old)
assert "Cmd::kInlineSpan" not in before
src += before.replace("Probe", "Prior")
src = src.replace("    Assembled out;", """    Assembled out;
    StreamSpan seen{};
    uint16_t recorded[8]{};
    uint32_t primitive=0, offset=0;
""").replace("        assert(Assemble(s, prim, start, n, p, out));", """
        assert(t_copies && p && n==8);
        seen=(*t_copies)[0].span;
        primitive=prim;
        offset=start;
        std::memcpy(recorded,p,16);
        assert(Assemble(s, prim, start, n, p, out));
""")
src += r"""
#include <chrono>
#include <cstdio>

template<class T> void init(T& p, unsigned start, unsigned stride) {
    p.cur_ = p.NewBatch();
    p.cur_->bytes.reserve(4096);
    p.geometry_.Enable();
    p.state_.vs_handle=0x142;
    p.state_.base_vertex=start;
    p.state_.streams[0]={32,stride};
    kernel::W32(36,1024);
}
void compare(unsigned stride,unsigned last,unsigned base,unsigned first) {
    Prior a; Probe b;
    init(a,base,stride); init(b,base,stride);
    uint16_t ids[8]={0,1,2,3,4,5,6,uint16_t(last)};
    std::memset(ram+1024,42,100000);
    auto both=[&](bool inline_ok){
        Cmd x{Op::Draw},y{Op::Draw};
        x.a=y.a=6; x.b=y.b=first; x.c=y.c=8;
        size_t start=b.cur_->bytes.size();
        assert(a.CaptureGeometry(a.state_,x,(uint8_t*)ids,true));
        assert(b.CaptureGeometry(b.state_,y,(uint8_t*)ids,true));
        assert(x.d==y.d && x.data<=a.cur_->bytes.size() && y.data<=b.cur_->bytes.size());
        assert(bool(y.a&Cmd::kInlineSpan)==inline_ok);
        if(inline_ok) {
            assert((y.a & 255)==6 && y.b==1024 && y.size);
            assert(((y.a&~Cmd::kInlineSpan)>>8)==stride*(last+1));
            if(y.d>1)assert(start==b.cur_->bytes.size());
        } else assert(y.a==x.a && y.b==x.b);
        ram[1024]^=1;
        a.play(x); b.play(y);
        ram[1024]^=1;
        assert(!recorded_indices && !t_copies && !b.replay_copies_[0].data);
        assert(a.out.buffer_count==1 && b.out.buffer_count==1);
        auto& u=a.out.buffers[0]; auto& v=b.out.buffers[0];
        assert(u.bytes==v.bytes && !std::memcmp(u.src,v.src,u.bytes));
        assert(a.primitive==6 && b.primitive==6 && a.offset==first && b.offset==first);
        assert(!std::memcmp(a.recorded,ids,16) && !std::memcmp(b.recorded,ids,16));
        assert(a.seen.base==b.seen.base && a.seen.from==b.seen.from && a.seen.bytes==b.seen.bytes);
        assert(a.out.index_count==b.out.index_count && a.out.draw_count==b.out.draw_count);
        if(last<32) assert(a.out.index_count==8 && !std::memcmp(a.out.index_src,b.out.index_src,16));
        else assert(!a.out.index_count && a.out.draw_count==8);
    };
    bool eligible=!first && !base && stride*(last+1)<=65536;
    both(eligible);
    ids[2]=5; both(eligible);
    ram[1024+base*stride+1]=1;both(false);
    delete a.cur_; delete b.cur_;
}
template<class T> void bench(T& p){
    init(p,0,24);
    uint16_t ids[32]{};
    for(unsigned j=0;j<32;j++)ids[j]=j;
    unsigned sum=0;
    auto t=std::chrono::steady_clock::now();
    for(unsigned i=0;i<1000000;i++){
        Cmd c{Op::Draw};c.a=6;c.c=32;
        p.cur_->bytes.clear();
        assert(p.CaptureGeometry(p.state_,c,(uint8_t*)ids,true));
        sum+=c.size;
    }
    assert(sum);
    double ns=std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-t).count();
    printf("%.2f ns/capture, %zu metadata bytes\n",ns/1e6,p.cur_->bytes.size());
    delete p.cur_;
}
int main(int argc,char**){
    g_native_polygons=true;
    if(argc==1){
        compare(24,7,0,0); compare(32,2047,0,0); compare(32,2048,0,0);
        compare(24,31,1,0); compare(24,31,0,9);
        puts("PASS separate vs inline, bounds, start, offset, edited indices and changed vertices");
    } else {
        for(unsigned i=0;i<3;i++){Prior a; Probe b;bench(a);bench(b);}
    }
}
"""
with tempfile.TemporaryDirectory(prefix="th4-packet23-") as tmp:
    exe = Path(tmp)/"packet.exe"
    subprocess.run(["g++","-std=c++20","-O2","-Iwork/runtime","-x","c++","-","-o",exe],
                   input=src.encode("ascii"),check=True)
    subprocess.run([exe],cwd=tmp,env=dict(os.environ,THPS_VERIFY_STATIC="1"),check=True)
    bench = dict(os.environ)
    bench.pop("THPS_VERIFY_STATIC",None)
    subprocess.run([exe,"time"],cwd=tmp,env=bench,check=True,timeout=45)
