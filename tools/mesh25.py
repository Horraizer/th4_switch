"""Specialize the two constant argument shapes of GeometryStore::Capture."""

ENTRY = "    bool CaptureGeometry(const State& s, Cmd& c, const uint8_t* indices, bool copy) {"
INDEX = """            uint32_t saved;
            if (bounded && c.c <= 32768 &&
                geometry_.Capture(cur_->geometry, cur_->id, uint32_t(uintptr_t(indices)),
                                  c.c * 2, indices, saved, &c.limits.lo, &c.limits.hi))
                c.d = saved + 2;
            else if (bounded) PutIndices(c, indices);
            else c.data = Put(indices, size_t(c.c) * 2);"""
FAST = """            if (bounded) {
                if (c.c > 32768 || !SaveIndices25(c, indices)) PutIndices(c, indices);
            } else c.data = Put(indices, size_t(c.c) * 2);"""
VERTEX = "geometry_.Capture(cur_->geometry, cur_->id, sp.from, sp.bytes, src, "
HELPERS = """    // Clone only the store probe for each argument shape. Keep the
    // caller small and share the vertex clone across all stream counts.
    // Both still run the store's full byte check and lifetime accounting.
    [[gnu::flatten, gnu::noinline]]
    bool SaveIndices25(Cmd& c, const uint8_t* indices) {
        uint32_t saved;
        if (!geometry_.Capture(cur_->geometry, cur_->id, uint32_t(uintptr_t(indices)),
                               c.c * 2, indices, saved, &c.limits.lo, &c.limits.hi)) return false;
        c.d = saved + 2;
        return true;
    }

    [[gnu::flatten, gnu::noinline]]
    bool SaveVertices25(const StreamSpan& sp, const void* src, uint32_t& saved) {
        return geometry_.Capture(cur_->geometry, cur_->id, sp.from, sp.bytes, src, saved);
    }

"""
OPS = [(INDEX, FAST)] + [
    (VERTEX + target + ")", "SaveVertices25(sp, src, " + target + ")")
    for target in ("saved", "at[i]")
]


def original(text):
    if HELPERS not in text:
        return text
    text = text.replace(HELPERS, "")
    for old, new in OPS:
        text = text.replace(new, old)
    return text


def runtime(path, text, edit):
    if path != "gpu/render_thread.cpp":
        return text
    raw = original(text)
    if (raw.count(ENTRY) != 1 or "SaveIndices25" in raw or "SaveVertices25" in raw or
            raw.count("geometry_.Capture(") != 3 or "CaptureSpan24(" not in raw):
        raise ValueError("Check mesh25 capture layout")
    new = raw
    for before, after in OPS:
        if new.count(before) != 1:
            raise ValueError("Check mesh25 argument shape")
        new = edit(new, before, after)
    new = edit(new, ENTRY, HELPERS + ENTRY)
    if text not in (raw, new):
        raise ValueError("Partial mesh25 overlay")
    return new
