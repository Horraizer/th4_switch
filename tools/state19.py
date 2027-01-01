"""Use exact 512-byte comparisons and omit snapshots for nonmergeable lists."""
RULE = "prim == 5 && s.streams[0].stride != 16"
OLD = """        QuadResources res;
        CaptureQuadResources(s, res);
#ifndef __SWITCH__
        RememberQuad(s, prim, count, src, res);
#endif"""
NEW = """        // Separate lists still take all their real snapshots in SendState.
        // No later eligible triangle can match their stream 0 stride.
        QuadResources res;
        const bool snapshot = !(""" + RULE + """);
        if (snapshot) CaptureQuadResources(s, res);
#ifndef __SWITCH__
        if (audit_enabled_) {
            if (!snapshot) CaptureQuadResources(s, res);
            RememberQuad(s, prim, count, src, res);
        }
#endif"""
STORE = "            last_quad_ = res;"
SAVE = """            if (snapshot) last_quad_ = res;
            else last_quad_.feedback = true;  // invalidate before the next comparison"""


COMPARE = "            return Same(a + off, b + off, len);"
SCAN = """            if (len == 512) return Changed512(a + off, b + off) == 0;
            return Same(a + off, b + off, len);"""


def runtime(path, text, edit, reverse=False):
    if path != "gpu/render_thread.cpp":
        return text
    for anchor in ("const bool separate = " + RULE + ";", "if (!separate && tail &&",
                   "res.feedback || last_quad_.feedback ||", "std::memcmp(&s.streams, &sent_.streams,"):
        if text.count(anchor) != 1:
            raise ValueError("Recheck list merge eligibility")
    if text.count("static uint64_t Changed512(") != 1:
        raise ValueError("Recheck exact block comparison")
    if text.count(COMPARE) != 1 or text.count(SCAN) != text.count(NEW):
        raise ValueError("Recheck snapshot comparison")
    counts = tuple(text.count(v) for v in (OLD, STORE, NEW, SAVE))
    if counts == (1, 1, 0, 0):
        return text if reverse else edit(edit(edit(text, OLD, NEW), STORE, SAVE), COMPARE, SCAN)
    if counts == (0, 0, 1, 1):
        return edit(edit(edit(text, NEW, OLD), SAVE, STORE), SCAN, COMPARE) if reverse else text
    raise ValueError("Recheck list snapshots")
