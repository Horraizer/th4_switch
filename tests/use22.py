"""Check resource fence timestamps against the full last-use map."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import use22

path = "gpu/render_thread.cpp"
q = (Path("work/runtime") / path).read_text("ascii")
ref = q
for a, b in use22.OPS:
    assert ref.count(b) == 1
    ref = ref.replace(b, a)
assert use22.runtime(path, ref, str.replace) == use22.runtime(path, q, str.replace) == q
for a, b in use22.OPS:
    try:
        use22.runtime(path, ref.replace(a, b), str.replace)
    except ValueError:
        continue
    raise AssertionError("Incomplete use cache change accepted")


def part(first, last):
    start = q.index(first)
    return q[start:q.index(last, start)]


cpp = r"""
#include <array>
#include <cassert>
#include <cstdio>
#include <cstdint>
#include <unordered_map>

struct Probe {
    struct Batch { uint64_t id; } batch, *cur_=&batch;
    std::unordered_map<uint32_t, uint64_t> last_use_;
""" + part("    struct UseSlot {", "    // the title thread's per-draw") + \
    part("    void Use(uint32_t header)", "    void Written(") + r"""
};
static Probe p;

int main() {
    uint32_t keys[8] = {4};
    unsigned count=1;
    for(uint32_t k=8;count<8;k+=4)
        if (p.UseIndex(k)==p.UseIndex(4)) keys[count++]=k;
    std::unordered_map<uint32_t,uint64_t> oracle;
    p.batch.id=0xffffff00ull;
    for(unsigned i=0;i<50000;i++){
        if(i%9==0) ++p.batch.id;
        uint32_t k=keys[i<1000 ? i%2 : ((i*31u)^(i/11u))%8];
        if(i>1000 && i%7==1) k=0;
        p.Use(k);
        if(k) oracle[k]=p.batch.id;
        if(i<1000) assert(p.last_use_.empty());
        assert(!p.LastUse(0));
        for(uint32_t v:keys) {
            assert(p.LastUse(v)==oracle[v]);
            // Busy and WaitResource use this same completion boundary.
            for(auto completed:{p.batch.id,p.batch.id-1,p.batch.id-4})
                assert((p.LastUse(v)>completed)==(oracle[v]>completed));
        }
    }
    assert(!p.last_use_.empty() && p.batch.id>0x100000000ull);
    puts("PASS 50000 uses, promotion, spill, reload, null and 64-bit batch fences");
}
"""
with tempfile.TemporaryDirectory(prefix="use22-") as tmp:
    exe = Path(tmp)/"probe.exe"
    subprocess.run(["g++", "-std=c++20", "-O2", "-x", "c++", "-", "-o", exe],
                   input=cpp.encode("ascii"), check=True)
    subprocess.run([exe], check=True)
