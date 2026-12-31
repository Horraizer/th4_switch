"""THPS4 immediate quads. Applied to the pinned SDK sources by prepare.py."""
from pathlib import Path

def overlay(name, text, edit, read):
    def include(file):
        return read(Path("tools") / file)
    def change(old, new):
        nonlocal text
        text = edit(text, old, new)
    if name == "gpu/backend.h":
        anchor = "    virtual void Draw(const State&"
        change(anchor, """    // Complete unindexed single-stream triangle or quad lists. False selects the UP ring.
    virtual bool DrawLists(const State&, uint32_t, uint32_t, const void*) { return false; }
""" + anchor)
    if name == "gpu/vertex.cpp":
        decl = "thread_local const std::array<StreamCopy, 16>* t_copies = nullptr;"
        change(decl, "")
        change("int CollectRegs(", decl + "\n\nint CollectRegs(")
        change("if (!st.vb) continue;", "if (!st.vb && !(t_copies && (*t_copies)[size_t(in.stream)].data)) continue;")
    if name == "gpu/render_thread.cpp":
        change('#include "gpu/vertex.h"', '#include "gpu/vertex.h"\n#include "gpu/texture.h"')
        change("{ State, Draw, Clear,", "{ State, Draw, Lists, Clear,")
        start = text.index("        std::array<uint32_t, 26> used;")
        end = text.index("        static const bool sync_draws", start)
        track = text[start:end]
        change(track, "        TrackDraw(s);\n")
        anchor = "    Batch* NewBatch() {"
        change(anchor, "    void TrackDraw(const State& s) {\n" + track.rstrip() + "\n    }\n\n" +
               include("queue.inc") + "\n" + include("../tests/queue_check.inc") + "\n" + anchor)
        change("        CaptureQuadResources(s, res);", """        CaptureQuadResources(s, res);
#ifndef __SWITCH__
        RememberQuad(s, prim, count, src, res);
#endif""")
        change("                inner_->Present(front);", """#ifndef __SWITCH__
                ReportQuads();
#endif
                inner_->Present(front);""")
        change("            case Op::Draw:", """            case Op::Lists: {
                std::array<StreamCopy, 16> copies{};
                copies[0] = {{0, 0, c.size}, data};
                UseStreamCopies(&copies);
#ifndef __SWITCH__
                CheckQuad(c.a, c.c);
#endif
                inner_->Draw(state_, c.a, 0, c.c, nullptr);
                UseStreamCopies(nullptr);
                break;
            }
            case Op::Draw:""")
        change("    void Present(const Surface& front) override {", """    void Present(const Surface& front) override {
        if (++quad_frames_ == 600) {
            LOGR("THPS4: 600 frames, UP batches: lists %u, merged %u, ring bytes avoided %llu",
                 quad_lists_, quad_merges_, (unsigned long long)quad_bytes_);
            quad_frames_ = quad_lists_ = quad_merges_ = 0;
            quad_bytes_ = 0;
        }""")
    if name == "xdk/d3d8.cpp":
        change("    auto stream = g_state.streams[0];\n    g_state.streams[0] = {UpVertices", """    auto stream = g_state.streams[0];
    const bool ribbon = prim == 5 && !(count % 3) && g_state.vs_handle == 0x42 && stride == 16;
    const bool quads = prim == 8 && !(count & 3) &&
        ((g_state.vs_handle == 0x144 && stride == 28) ||
         (g_state.vs_handle == 0x142 && stride == 24) ||
         (g_state.vs_handle == 0x042 && stride == 16));
    if ((quads || ribbon) && count <= 4096) {
        // Stream 0 comes from the command's owned bytes, with no guest VB.
        g_state.streams[0] = {0, stride};
        bool queued = g_backend->DrawLists(g_state, prim, count, vertices);
        g_state.streams[0] = stream;
        if (queued) return;
    }
    g_state.streams[0] = {UpVertices""")
        change("// reads the commands pushed since the last call:", include("packet.inc") +
               "\n// reads the commands pushed since the last call:")
        for limit,lib,begin in [("end", "false", "g_walk"), ("to", "true", "from")]:
            loop = "    for (uint32_t p = " + begin + "; p + 4 <= " + limit + ";) {"
            if lib == "true":
                left = text.index("void DrainPushImpl(")
                right = text.index("// the particle classes' packets", left)
                body = text[left:right].rstrip()
                change(body, edit(body, "            break;", "            if (RecoverQuad(p, to)) continue;\n            break;"))
            change(loop, loop + "\n        if (!g_im_prim && QuadPacket(p, " + limit + ", " + lib + ")) continue;")
        change("        if (!g_im_prim && QuadPacket(p, end, false)) continue;", """        const bool library = g_lib_seg_base && p >= g_lib_seg_base && end <= g_lib_seg_end;
        if (!g_im_prim && QuadPacket(p, end, library)) continue;""")
        change("        if ((head & 0xA0030003) || n * 4 > end - p) break;  // anything but a method header", """        if ((head & 0xA0030003) || n * 4 > end - p) {
            // A regular draw can visit the library's range before its kick.
            // Recover any unread complete particles before retiring that range.
            if (library && RecoverQuad(p, end)) continue;
            break;
        }""")
        anchor = '                if (g_im_prim && m >= 0x1800 && m < 0x2100) LOG_FIRST(8, "d3d: walk drops'
        change(anchor, "                if (library && m >> 2 < g_state.simple.size()) g_state.simple[m >> 2] = v;\n" +
               anchor.replace("if (g_im_prim", "else if (g_im_prim"))
        change("    g_walk = end;\n}", """    if (g_lib_seg_base && g_lib_next >= g_walk && g_lib_next < end && end <= g_lib_seg_end)
        g_lib_next = end;
    g_walk = end;
}""")
        old = "uint32_t g_lib_seg_base = 0, g_lib_seg_end = 0, g_lib_high = 0;"
        change(old, "")
        change("uint32_t g_walk = 0;", old + "\nuint32_t g_lib_next = 0;\nuint32_t g_walk = 0;")
        change("    Walk(Dev(kDevPush));\n    uint32_t need =", """    Walk(Dev(kDevPush));
    if (g_scratch_push && g_lib_seg_base >= g_scratch_push &&
        g_lib_seg_base < g_scratch_push + g_scratch_size)
        g_lib_next = g_lib_high = g_lib_seg_base = g_lib_seg_end = 0;
    uint32_t need =""")
        change("""    if (cur && (!g_lib_seg_base || cur < g_lib_seg_base)) g_lib_seg_base = cur;
    if (end) g_lib_seg_end = end;""", """    if (!cur || !end) return;
    // +4 names a refill threshold, not the allocation end. XDK 4928
    // accepts an aligned end strictly below threshold + 0x200. Only use
    // this slack when the entire extension is inside our own scratch.
    if (g_scratch_push && cur >= g_scratch_push && end >= g_scratch_push &&
        end <= g_scratch_push + g_scratch_size) {
        end += std::min(0x1FCu, g_scratch_push + g_scratch_size - end);
    }
    if (cur > end) return;
    // The same addresses may contain new particles after an allocator rewind.
    if (!g_lib_seg_base || end != g_lib_seg_end || cur < g_lib_next || cur < g_lib_high) {
        g_lib_seg_base = g_lib_next = g_lib_high = cur;
        g_lib_seg_end = end;
        if (g_scratch_push && cur >= g_scratch_push && cur < g_walk) g_walk = cur;
    }""")
        change("if (hi > g_lib_seg_base && hi <= g_lib_seg_end) DrainPush(g_lib_seg_base, hi);",
               "if (hi > g_lib_next && hi <= g_lib_seg_end) DrainPush(g_lib_next, hi);")
        start = text.index("// the particle classes' packets")
        end = text.index("// the library pushbuffer's segment", start)
        change(text[start:end], """// Only recover the unread suffix. Re-scanning decoded data submits the
// same alpha-blended particles twice, or interprets vertex bytes as commands.
void DrainPush(uint32_t from, uint32_t to) {
    std::lock_guard<std::recursive_mutex> lock(g_lock);
    if (to <= from) return;
    // A dispatch, a kick, the frame drain and the scratch walk can all
    // reference the same command bytes. Advance both consumers together.
    if (g_lib_seg_base && from >= g_lib_seg_base && to <= g_lib_seg_end) {
        from = std::max(from, g_lib_next);
        if (from >= to) return;
        g_lib_next = to;
    }
    if (g_walk && from >= g_scratch_push && to <= g_scratch_push + g_scratch_size) {
        if (g_walk < from) Walk(from);
        from = std::max(from, g_walk);
        if (from >= to) return;
        g_walk = to;
    }
    DrainPushImpl(from, to);
}

""")
        anchor = "HLE_STDCALL(D3DDevice_EndPush, 1) {\n    std::lock_guard<std::recursive_mutex> lock(g_lock);\n"
        change(anchor, anchor + include("endpush.inc"))
        anchor = "void DrainPushImpl(uint32_t from, uint32_t to) {"
        change(anchor, include("sparks.inc") + "\n" + anchor)
        anchor = "        if (!g_im_prim && QuadPacket(p, to, true)) continue;"
        change(anchor, "        if (!g_im_prim && RibbonPacket(p, to)) continue;\n" + anchor)
    return text
