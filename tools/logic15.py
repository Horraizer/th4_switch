"""Specialize finite segment-triangle tests before the cross-product call."""
from hashlib import sha256

ENTRY = "X86_FUNC(__imp__sub_00020E90)"
END = "X86_WEAK_FUNC(sub_00020E90,"
PIN = "46b69b1c6e850985e772164954d907aa8993ea96f86c537df0840d5113e3d47a"
HEAD = "#ifdef THPS_REFERENCE_LOGIC15\n"
MID = "#else  // THPS_REFERENCE_LOGIC15\n"
TAIL = "#endif  // THPS_REFERENCE_LOGIC15\n"

# Speculate without guest stores. Only accept disjoint vectors in a single
# mapping bank and a standard D-stack. No mirror maps into that stack.
FAST = r"""
template<bool single>
static inline int prefix15(X86Context& __restrict ctx,uint8_t* base){
    const uint32_t s=ctx.esp-68u;
    if(s-0xd0000000u>0x10000000u-96u) return 0;
    auto safe=[&](uint32_t v){
        return v-s+15u>=111u && (v&0x03ffffffu)<=0x04000000u-16u;
    };
    auto ptr=[&](uint32_t v){return base+thps_va(v);};
    auto f=[](uint8_t* p,int i){float x;std::memcpy(&x,p+4*i,4);return double(x);};
    // Match x87_prec. Stores to guest float round in both modes.
    auto r=[](double x){return single?double(float(x)):x;};
    auto arg=[&](int off){uint32_t x;std::memcpy(&x,base+s+off,4);return x;};
    uint32_t dir=arg(76), a=arg(80), b=arg(84), c=arg(88);
    if(!safe(a)||!safe(b)||!safe(c)||!safe(dir)) return 0;
    auto delta=[&](uint32_t v,int i){return double(float(f(ptr(v),i)-f(ptr(a),i)));};
    double x=delta(b,0), y=delta(b,1), z=delta(b,2), w=delta(b,3);
    double u=delta(c,0), v=delta(c,1), h=delta(c,2);
    double dx=f(ptr(dir),0),dy=f(ptr(dir),1),dz=f(ptr(dir),2);
    double px=r(r(h*dy)-r(v*dz)), py=r(r(u*dz)-r(h*dx)), pz=r(r(v*dx)-r(u*dy));
    double last=r(py*y), det=r(r(r(z*pz)+r(px*x))+last);
    double epsilon=X86_MEMF32(0x18ed30);
    if(!std::isfinite(det)||!std::isfinite(epsilon)||!std::isfinite(w)) return 0;
    bool first=det<epsilon, proceed=false;
    double tx=0,ty=0,tz=0,tw=0,inv=0,t=0;
    uint32_t high=c;
    if(!first){
        high=arg(72);
        if(!safe(high)||det==0) return 0;
        inv=double(float(r(double(X86_MEMF32(0x18ed2c))/det)));
        tx=delta(high,0);ty=delta(high,1);tz=delta(high,2);tw=delta(high,3);
        last=r(tx*px);
        t=r(r(r(r(tz*pz)+r(ty*py))+last)*inv);
        double key=double(float(t));
        if(!std::isfinite(key)||!std::isfinite(tw)) return 0;
        if(key<X86_MEMF32(0x18ed28)) x87_compare(ctx,key,X86_MEMF32(0x18ed28));
        else {
            double upper=X86_MEMF32(0x18f8fc);
            if(!std::isfinite(upper)) return 0;
            x87_compare(ctx,key,upper);
            proceed=key<=upper;
        }
    }else x87_compare(ctx,det,epsilon);
    // Commit just the writes and x87 slots visible at the selected exit.
    std::memcpy(base+s,&ctx.esi,4);
    auto store=[&](int off,float val){std::memcpy(base+s+off,&val,4);};
    store(20,x);store(24,y);store(28,z);store(32,w);
    store(4,u);store(8,v);store(12,h);
    if(!first){
        store(80,inv);store(36,tx);store(40,ty);store(44,tz);store(48,tw);store(84,t);
    }
    uint32_t top=ctx.top&7;
    ctx.st[(top-1)&7]=first?px:double(float(t));
    ctx.st[(top-2)&7]=py;ctx.st[(top-3)&7]=pz;
    ctx.st[(top-4)&7]=first?det:t;ctx.st[(top-5)&7]=last;
    ctx.top=first?(top-4)&7:top;
    ctx.eax=(high&0xffff0000u)|(x87_status(ctx)&(proceed?0xffffu:0xff00u));
    ctx.top=top;ctx.ecx=a;
    if(proceed){ctx.esp=s;ctx.esi=dir;return 2;}
    ctx.esp+=4;
    return 1;
}
"""

def original(text):
    if "THPS_REFERENCE_LOGIC15" not in text:
        return text
    if any(text.count(tag) != 1 for tag in (HEAD, MID, TAIL)):
        raise ValueError("Malformed collision overlay")
    a, rest = text.split(HEAD)
    old, rest = rest.split(MID)
    _, b = rest.split(TAIL)
    return a + old + b


def overlay(text, edit):
    raw = original(text)
    if raw.count(ENTRY) != 1 or raw.count(END) != 1:
        raise ValueError("Unexpected collision entry")
    old = raw[raw.index(ENTRY):raw.index(END)]
    if sha256(old.encode("ascii")).hexdigest() != PIN:
        raise ValueError("Unexpected collision translation")
    slow = old.replace(ENTRY, "X86_FUNC(thps_triangle15_ref)")
    jump = """    int mode=(ctx.fcw&0x300)?prefix15<false>(ctx,base):prefix15<true>(ctx,base);
    if(!mode) return thps_triangle15_ref(ctx,base);
    if(mode==1) return;
    goto resume15;
"""
    suffix = old[old.index("loc_00020F3D:"):old.index("loc_00020F46:")]
    fast = slow + FAST + old[:old.index("\t// 00020E90 ")] + jump + suffix
    fast += "resume15:\n" + old[old.index("\t// 00020FC8 "):]
    result = edit(raw, old, HEAD + old + MID + fast + TAIL)
    if text not in (raw, result):
        raise ValueError("Modified collision overlay")
    return result
