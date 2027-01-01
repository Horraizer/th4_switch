"""Fuse bounded 24-byte FVF setup with the producer's commitment check."""
ANCHOR = "    bool CopyVertices(const State& s, Cmd& c, bool bounded = false) {"
BEFORE = """            if (!DrawFvfSpan(s, c.a, first, span, ip, sp, limits) ||
                !sp.bytes || sp.bytes > kMaxCopy || uint64_t(sp.from) + sp.bytes > (1ull << 32) ||
                !mem::IsCommitted(sp.from) || !mem::IsCommitted(sp.from + sp.bytes - 1))
                return false;"""
AFTER = """            if (!CaptureSpan24(s, c.a, first, span, ip, sp, limits, kMaxCopy)) return false;"""
HELPER = """    static inline bool CaptureSpan24(const State& s, uint32_t prim, uint32_t first,
                                     uint32_t span, const uint8_t* ip, StreamSpan& sp,
                                     IndexLimits* limits, uint32_t maxCopy) {
        const auto& st = s.streams[0];
        // The bounded path already has exact min/max from the frozen indices.
        // Keep DrawFvfSpan's uint32_t address arithmetic and reread Data.
        if (!limits && !ip && s.vs_handle == 0x142 && st.stride == 24) {
            if (!st.vb || !span || prim - 1u >= 10u) return false;
            sp.base = mem::VirtualFromPhysical(kernel::R32(st.vb + 4u));
            sp.from = sp.base + first * 24u;
            sp.bytes = span * 24u;
        } else if (!DrawFvfSpan(s, prim, first, span, ip, sp, limits)) {
            return false;
        }
        if (!sp.bytes || sp.bytes > maxCopy) return false;
        // IsCommitted accepts this entire physical bank unconditionally.
        // Use the original endpoint checks for every other span.
        if (sp.bytes <= mem::kPhysicalSize &&
            sp.from - mem::kContiguousBase <= mem::kPhysicalSize - sp.bytes) return true;
        return uint64_t(sp.from) + sp.bytes <= (1ull << 32) &&
               mem::IsCommitted(sp.from) && mem::IsCommitted(sp.from + sp.bytes - 1);
    }

"""


def runtime(path, text, edit):
    if path != "gpu/render_thread.cpp":
        return text
    if text.count(ANCHOR) != 1 or "Cmd::kInlineSpan" not in text:
        raise ValueError("Unexpected capture layout")
    if text.count(HELPER + ANCHOR) == text.count(AFTER) == 1 and BEFORE not in text:
        return text
    if text.count(BEFORE) != 1 or "CaptureSpan24" in text:
        raise ValueError("Unexpected FVF capture")
    return edit(edit(text, ANCHOR, HELPER + ANCHOR), BEFORE, AFTER)
