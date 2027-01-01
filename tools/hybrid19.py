"""Own fixed-format UP strips and fans directly in the recording batch."""

API = "    virtual bool DrawLists(const State&, uint32_t, uint32_t, const void*) { return false; }"
RING = "    g_state.streams[0] = {UpVertices(vertices, count * stride), stride};"
END = "    // Silent PC diagnostic only. Record each original list before the queue"
LAYOUT = "                    (prim == 8 ? a.native_prim == 8 : prim == 5 && a.native_prim == 0 &&"
REPORT = "            ++audit_lists_;"

CALL = """    // Strips and fans need their own command. A list-only backend
    // still receives the original ring-backed draw.
    if (!complete && fixed && count <= 4096) {
        g_state.streams[0] = {0, stride};
        const bool queued = [&](auto& backend) {
            if constexpr (requires { backend.DrawOwnedUp(g_state, prim, count, vertices); })
                return backend.DrawOwnedUp(g_state, prim, count, vertices);
            return false;
        }(*g_backend);
        g_state.streams[0] = stream;
        if (queued) return;
    }
"""

OWN = """    bool DrawOwnedUp(const State& s, uint32_t prim, uint32_t count, const void* src) override {
        if (count > 4096 || !src || s.streams[0].vb ||
            !((prim == 4 && count >= 2) || ((prim == 6 || prim == 7) && count >= 3))) return false;
        const auto stride = s.streams[0].stride;
        if (!((s.vs_handle == 0x42 && stride == 16) || (s.vs_handle == 0x142 && stride == 24) ||
              (s.vs_handle == 0x144 && stride == 28))) return false;
        static const bool diag = [] {
            const char* v = std::getenv("FNR3_DRAW_COPY");
            return std::getenv("FNR3_SYNC_DRAWS") || std::getenv("FNR3_WIDE_VIEW") ||
                   (v && !std::strcmp(v, "0"));
        }();
        if (diag || g_track_state || !ring_ || !g_draw_copy.load(std::memory_order_relaxed) ||
            !g_native_polygons.load(std::memory_order_relaxed) || s.simple[kMCountEnable >> 2]) return false;
        const Stamp t = StampNow();
#ifndef __SWITCH__
        if (audit_enabled_) {
            QuadResources res;
            CaptureQuadResources(s, res);
            RememberQuad(s, prim, count, src, res);
        }
#endif
        SendState(s);
        Cmd c{Op::Lists};
        c.a = prim;  // Never 5 or 8, so no list can append to this command.
        c.c = count;
        c.size = count * stride;
        c.data = Put(src, c.size);
        cur_->cmds.push_back(c);
        TrackDraw(s);  // May submit. Retain no pointers into that batch.
        ++perf_draws_;
        ++perf_copied_;
        perf_copied_bytes_ += c.size;
        perf_capture_ns_ += StampNs(t);
        return true;
    }

"""
CHECK = """                    (prim == 4 ? a.native_prim == 0 && a.topology == Topology::Lines && a.strip :
                     prim == 6 ? a.native_prim == 0 && a.topology == Topology::Triangles && a.strip :
                     prim == 7 ? a.native_prim == 7 && !a.strip :
"""
COUNT = """            if (prim != 5 && prim != 8) {
                RequireQuad(item.count == count, "merged UP strip or fan");
                ++audit_owned_;
                audit_owned_bytes_ += vb.bytes;
                return;
            }
"""
LOG = """        std::fprintf(stderr, "verified owned UP: draws %u, ring bytes avoided %llu\\n",
                     audit_owned_, (unsigned long long)audit_owned_bytes_);
        audit_owned_ = 0;
        audit_owned_bytes_ = 0;
"""
AUDIT = "    uint64_t audit_bytes_ = 0;"
TOTAL = "        audit_bytes_ = 0;"
PATCH = {
    "gpu/backend.h": [(API, API + "\n    // Fixed stream zero, independent strip or fan, up to 4096 vertices.\n"
                       "    virtual bool DrawOwnedUp(const State&, uint32_t, uint32_t, const void*) { return false; }")],
    "xdk/d3d8.cpp": [(RING, CALL + RING)],
    "gpu/render_thread.cpp": [
        ("#ifndef __SWITCH__\n" + END, OWN + "#ifndef __SWITCH__\n" + END),
        (LAYOUT, CHECK + LAYOUT.replace("                    (", "                     ")),
        (AUDIT, AUDIT + "\n    uint32_t audit_owned_ = 0;\n    uint64_t audit_owned_bytes_ = 0;"),
        (REPORT, COUNT + REPORT), (TOTAL, LOG + TOTAL)],
}


def runtime(path, text, edit):
    pairs = PATCH.get(path)
    if not pairs:
        return text
    before = text
    for old, new in pairs:
        if before.count(new) == 1:
            before = before.replace(new, old)
    if any(key in before for key in ("DrawOwnedUp(", "audit_owned_", "verified owned UP:")):
        raise ValueError("Altered UP capture patch in " + path)
    after = before
    for old, new in pairs:
        if after.count(old) != 1:
            raise ValueError("Unexpected UP capture site in " + path)
        after = edit(after, old, new)
    if text not in (before, after):
        raise ValueError("Partial UP capture patch in " + path)
    return after
