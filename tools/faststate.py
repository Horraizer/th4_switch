"""Track only register banks for which the 4928 writer set is known."""
import re
from pathlib import Path


def runtime(name, text, edit):
    if name == "xdk/d3d8.cpp":
        # Simple state is also changed by ApplyPixelConstants in gpu/texture.cpp.
        # Those four sites already call TouchSimple. The rest of State, including
        # inline guest deferred writes, retains the original comparison path.
        text = edit(text, "g_state = gpu::State{};", "g_state = gpu::State{};\n    gpu::TouchAllState();")
        text, count = re.subn(r"g_state\.simple\[([^]]+)\] = (\w+);", r"WriteSimple(\1, \2);", text)
        if count != 7:
            raise ValueError("Unexpected simple state writer count")
        text = edit(text, "gpu::State g_state;", """gpu::State g_state;
inline void WriteSimple(uint32_t i, uint32_t value) {
    if (g_state.simple[i] == value) return;
    gpu::TouchSimple(g_state, i);
    g_state.simple[i] = value;
}""")
        text = edit(text, "        g_state.vsc[58] =", "        gpu::TouchVsc(g_state, 58, 2);\n        g_state.vsc[58] =")
        text = edit(text, "if (reg < 192) g_state.vsc[reg] = v;",
                    "if (reg < 192) { gpu::TouchVsc(g_state, reg); g_state.vsc[reg] = v; }")
        text = edit(text, "    if (reg < 192) std::memcpy(g_state.vsc",
                    "    gpu::TouchVsc(g_state, reg);\n    if (reg < 192) std::memcpy(g_state.vsc")
        for size in ("4", "dwords / 4"):
            loop = f"    for (uint32_t i = 0; i < {size} && reg + i < 192; i++) std::memcpy(g_state.vsc"
            text = edit(text, loop, f"    gpu::TouchVsc(g_state, reg, {size});\n" + loop)
        if text.count("g_state.vsc[") != 7 or text.count("gpu::TouchVsc(") != 6:
            raise ValueError("Unexpected constant bank writers")
    if name != "gpu/render_thread.cpp":
        return text
    text = edit(text, '#include "gpu/backend.h"', '#include "gpu/backend.h"\n#include "xdk/d3d8.h"')
    for start, mid, end in (("simple", "rs", "textures"), ("vsc", "psc", "rt")):
        text = edit(text, f"        {{At(s, &s.{start}), At(s, &s.{end}) - At(s, &s.{start})}},",
                    f"""        {{At(s, &s.{start}), At(s, &s.{mid}) - At(s, &s.{start})}},
        {{At(s, &s.{mid}), At(s, &s.{end}) - At(s, &s.{mid})}},""")
    text = edit(text, "        if (audit_state_) CaptureExpected(s, cur_->expected.emplace_back());", r"""        if (audit_state_ && audit_saved_ >= (1ull << 30)) {
            std::fprintf(stderr, "verified register bytes: skipped %llu checked %llu\n",
                         (unsigned long long)audit_saved_, (unsigned long long)audit_checked_);
            audit_saved_ = audit_checked_ = 0;
        }
        if (audit_state_) CaptureExpected(s, cur_->expected.emplace_back());""")
    text = edit(text, "    void TrackDraw(const State& s) {",
                Path("tools/banks.inc").read_text("ascii") + "\n    void TrackDraw(const State& s) {")
    text = edit(text, """        for (const Range& r : ranges_)
            if (!Same(a + r.off, b + r.off, r.len)) return false;
        return true;""", """        const bool same = VisitRanges(s, [&](size_t off, size_t len) {
            return Same(a + off, b + off, len);
        });
#ifndef __SWITCH__
        if (audit_state_ && same) for (const Range& r : ranges_)
            RequireQuad(Same(a + r.off, b + r.off, r.len), "false quad match");
#endif
        return same;""")
    text = edit(text, """            // Compare stable spans in larger runs. Changes still use the exact 64-byte wire format.
            for (const Range& r : ranges_) {
                for (size_t off = r.off, end = r.off + r.len; off < end; off += 512) {
                    const size_t stop = std::min(off + 512, end);
                    if (stop - off >= 256 && Same(sent + off, now + off, stop - off)) continue;
                    for (size_t p = off; p < stop; p += 64)
                        Delta(sent + p, now + p, std::min<size_t>(64, stop - p));
                }
            }""", """            VisitRanges(s, [&](size_t off, size_t len) {
                if (len >= 256 && Same(sent + off, now + off, len)) return true;
                for (size_t p = off; p < off + len; p += 64)
                    Delta(sent + p, now + p, std::min<size_t>(64, off + len - p));
                return true;
            });
            previous_device_ = &s == &d3d::State();
#ifndef __SWITCH__
            if (audit_state_) for (const Range& r : ranges_)
                RequireQuad(Same(sent + r.off, now + r.off, r.len), "missed register write");
#endif""")
    return text
