"""Compare grouped header validation with the full 0.23 path."""
import queue07 as base
import headers24

old = base.q
for before,after in headers24.OPS:
    assert old.count(after) == 1
    old = old.replace(after,before)
assert headers24.runtime(base.name,old,str.replace) == base.q

cpp = base.preamble + base.probe("Prior",old) + base.probe("Grouped",base.q) + r"""
#undef __SWITCH__
using kernel::W32;
void reset() {
    s=State{};
    CleanState();
    g_track_state=false;
    memset(kernel::ram,0x39,4096);
    s.palettes={64,0x08000081u,0xf00000c1u,0};
    s.rt.header=256; s.zs.header=321;
    for(auto h:s.palettes) if(h) W32(h,0x30001);
    W32(256,0x50001); W32(321,0x50001);
    s.textures[0]=513; s.streams[0]={600,24};
    W32(513,0x40001); W32(600,0x00001);
}
template<class T> void send(T& p,Op prev) {
    p.b.cmds.clear();
    p.b.bytes.clear();
    p.b.cmds.push_back(Cmd{prev});
    if(g_track_state) TouchAllState();
    p.SendState(s);
}
void check() {
    Prior a; Grouped b;
    reset(); a.init(); b.init();
    unsigned n=0;
    auto step=[&](Op prev=Op::Draw) {
        send(a,prev); send(b,prev);
        assert(a.b.bytes==b.b.bytes && a.b.cmds.size()==b.b.cmds.size());
        auto& x=a.b.cmds.back(); auto& y=b.b.cmds.back();
        assert(x.op==y.op && x.data==y.data && x.size==y.size);
        ++n;
    };
    step(Op::Flush); step();
    assert(b.SamePalettes24(s) && b.SameTargets24(s));
    for(int j=0;j<5;++j) {
        auto& h=j<3?s.palettes[j]:(j==3?s.rt.header:s.zs.header);
        unsigned len=j<3?12:20, prev=h;
        h=4096-len;
        W32(h,j<3?0x30000:0x50000);
        step(); step();
        for(unsigned k=0;k<len;++k) {
            kernel::ram[h+k]^=(k==2?8:1);
            assert(j<3?!b.SamePalettes24(s):!b.SameTargets24(s));
            step(); step();
            kernel::ram[h+k]^=(k==2?8:1);
            step();
        }
        h=prev; step();
    }
    for(unsigned i=0;i<32000;++i) {
        if(i%71==0) {reset();step(Op::Flush);step();}
        unsigned slot=i%5;
        unsigned h=slot<3?s.palettes[slot]:(slot==3?s.rt.header:s.zs.header);
        if(h) {
            W32(h,((i/7)%8<<16)|(i%5));
            kernel::ram[(h&0x3ffffff)+(i%12)]^=1;
        }
        s.palettes[3]=i%11?0:384;
        s.palettes[1]=i%23?129:0;
        s.zs.header=i%37?321:0;
        s.rt.size=i%3;
        a.ring_=b.ring_=i%47?1:0;
        g_track_state=i%29==0;
        step(i%31?Op::Draw:Op::Copy);
        step();
    }
    printf("PASS %u grouped/reference sends, all 76 bytes, aliases, guard page and rebinding\n",n);
}
template<class T> double bench(int mode,size_t& bytes) {
    T p; reset(); p.init(); send(p,Op::Flush);
    bytes=0;
    auto start=Clock::now();
    for(unsigned i=0;i<400000;++i) {
        W32(604,i);
        if(mode) {
            s.textures[0]=1024+32*(i%32);
            W32(s.textures[0],0x40001);
            if(i%35==0) s.palettes[2]=i&1?193:448;
            W32(448,0x30001);
        }
        if(mode==2) {W32(68,i);W32(265,i);}
        send(p,Op::Draw); bytes+=p.b.bytes.size();
    }
    return Ns(start)/4e5;
}
int main() {
    kernel::ram=static_cast<uint8_t*>(VirtualAlloc(nullptr,8192,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE));
    DWORD old;
    assert(kernel::ram && VirtualProtect(kernel::ram+4096,4096,PAGE_NOACCESS,&old));
    check();
    for(int mode=0;mode<3;++mode)
        for(int k=0;k<5;++k) {
            size_t x,y;
            double prior,group;
            if(k%2){group=bench<Grouped>(mode,y);prior=bench<Prior>(mode,x);}
            else {prior=bench<Prior>(mode,x);group=bench<Grouped>(mode,y);}
            assert(x==y && x);
            printf("mode %d prior %.1f grouped %.1f host ns/send, %zu bytes\n",mode,prior,group,x);
        }
    VirtualFree(kernel::ram,0,MEM_RELEASE);
}
"""
base.run(cpp)
