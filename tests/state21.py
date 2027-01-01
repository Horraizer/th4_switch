"""Compare real range lists, every dirty block and device resets with 0.20."""
from pathlib import Path
import os, subprocess, sys, tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import state21 as patch

versions = []
for path, changes in patch.CHANGES.items():
    q = (Path("work/runtime") / path).read_text("ascii")
    old = q
    for a, b in changes:
        assert old.count(b) == 1
        old = old.replace(b, a)
    assert patch.runtime(path, old, str.replace) == patch.runtime(path, q, str.replace) == q
    for a, b in changes:
        try:
            patch.runtime(path, old.replace(a, ""), str.replace)
        except ValueError:
            continue
        raise AssertionError(path)
    versions.append((old, q))
assert patch.runtime("other", "", str.replace) == ""
assert "static const State s;" not in versions[0][1]


def part(src, start, end):
    i = src.index(start)
    return src[i:src.index(end, i)]


def probe(name, queue, device):
    reset = part(device, "    // Under the device lock" if name == "After" else patch.RESET,
                 "    g_state.viewport =")
    return "namespace " + name + " {\n" + part(queue, "struct Range {", "// equal bytes,") + r"""
struct Table {
    std::vector<Range> ranges_=StateRanges(),pieces_;
    std::vector<uint32_t> piece_at_;
    Table(){
""" + part(queue, "        const size_t bits = std::size(g_state_dirty)", "        size_t covered") + r"""
    }
};
State g_state;
[[gnu::noinline]] void reset(){
""" + reset + "}\n}\n"


cpp = r"""
#include "gpu/state.h"
#include <cassert>
#include <chrono>
#include <cstddef>
#include <cstdio>
#include <cstring>
#include <type_traits>
using namespace gpu;
""" + probe("Before", *[v[0] for v in versions]) + probe("After", *[v[1] for v in versions]) + r"""
void compare(const auto& a, const auto& b){
    assert(a.size()==b.size());
    for(size_t i=0;i<a.size();++i)
        assert(a[i].off==b[i].off && a[i].len==b[i].len);
}
void resetCheck(State& s,void (*reset)()){
    auto* address=&s;
    unsigned order=0;
    s.vs.reset(new VertexShader,[&](auto p){ order=order*10+1; delete p; });
    s.ps.reset(new PixelShader,[&](auto p){ order=order*10+2; delete p; });
    std::weak_ptr<VertexShader> vs=s.vs;
    std::weak_ptr<PixelShader> ps=s.ps;
    auto* b=reinterpret_cast<unsigned char*>(&s);
    constexpr size_t head=offsetof(State,vs), tail=offsetof(State,vsc);
    std::memset(b,0xa5,head);
    std::memset(b+tail,0x5a,sizeof(s)-tail);
    CleanState();
    reset();
    assert(order==12 && !s.vs && !s.ps && vs.expired() && ps.expired());
    assert(&s==address);
    const State defaults{};
    auto* expected=reinterpret_cast<const unsigned char*>(&defaults);
    assert(!std::memcmp(b,expected,head));
    assert(!std::memcmp(b+tail,expected+tail,sizeof(s)-tail));
    for(auto word:g_state_dirty) assert(word==~uint64_t(0));
    auto retained=std::make_shared<VertexShader>();
    retained->decl.push_back(42);
    s.vs=retained;
    reset();
    assert(!s.vs && retained.use_count()==1 && retained->decl[0]==42);
}
template<class T> [[gnu::noinline]] size_t setup(){
    T t;
    return t.piece_at_.back()+t.pieces_.back().len;
}
template<class F> double bench(F f){
    size_t sum=0;
    auto start=std::chrono::steady_clock::now();
    for(unsigned i=0;i<3000;++i) sum+=f();
    auto elapsed=std::chrono::steady_clock::now()-start;
    assert(sum);
    return std::chrono::duration<double,std::nano>(elapsed).count()/3000;
}
int main(){
    Before::Table a; After::Table b;
    compare(a.ranges_,b.ranges_);
    compare(a.pieces_,b.pieces_);
    assert(a.piece_at_==b.piece_at_ && b.piece_at_.back()==b.pieces_.size());
    assert(b.piece_at_.size()==std::size(g_state_dirty)*64+1);
    size_t bytes=0;
    for(size_t i=0;i+1<b.piece_at_.size();++i)
        for(size_t j=b.piece_at_[i];j<b.piece_at_[i+1];++j){
            auto p=b.pieces_[j];
            assert(p.len && p.off>=64*i && p.off+p.len<=64*(i+1));
            bytes+=p.len;
        }
    resetCheck(Before::g_state,Before::reset);
    resetCheck(After::g_state,After::reset);
    printf("PASS State %zu, ranges %zu, pieces %zu, covered %zu, offsets %zu, reset and ownership\n",
           sizeof(State),b.ranges_.size(),b.pieces_.size(),bytes,b.piece_at_.size());
    double times[4][7];
    for(int i=0;i<7;i++) for(int k=0;k<2;k++){
        bool fast=(i+k)&1;
        times[fast][i]=fast?bench(setup<After::Table>):bench(setup<Before::Table>);
        times[fast+2][i]=fast?bench([]{After::reset();return After::g_state.viewport.w;}):
                              bench([]{Before::reset();return Before::g_state.viewport.w;});
    }
    for(auto& row:times) std::sort(row,row+7);
    printf("Host median ns setup %.1f -> %.1f, reset %.1f -> %.1f\n",
           times[0][3],times[1][3],times[2][3],times[3][3]);
}
"""
with tempfile.TemporaryDirectory(prefix="th4-state21-") as tmp:
    env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
    exe = Path(tmp) / "probe.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-Iwork/runtime", "-x", "c++", "-", "-o", str(exe)],
                   input=cpp.encode("ascii"), env=env, check=True)
    subprocess.run([exe], cwd=tmp, env=env, check=True, timeout=30)
