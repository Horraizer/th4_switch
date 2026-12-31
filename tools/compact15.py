"""Make State and Draw records fit two per cache line on Cortex-A57."""

# The one-based shader indices also encode changes to null. A zero field
# means no change. Copy and Present alone own extra Surface payloads, stored
# by offset with the batch so vector growth never invalidates their data.
CHANGES = (
    ("    IndexLimits limits{};", "    union { IndexLimits limits{}; float f; };  // Draw bounds or Clear depth"),
    ("    float f = 0;", "    // Batch offsets are valid through replay, including after vector growth."),
    ("""    int32_t vs = -1, ps = -1;     // index in Batch::vs / ps: the shader changed
    Surface s1, s2;
};""", """    // State: a/b are one-based VS/PS changes. Copy/Present: size is
    // the byte offset of the captured Surface values (zero is valid).
};
static_assert(sizeof(Cmd) == 32 && std::is_trivially_copyable_v<Surface>);"""),
    ("        c.s1 = src;\n        c.s2 = dst;", """        const Surface surfaces[2] = {src, dst};
        c.size = Put(surfaces, sizeof(surfaces));"""),
    ("        c.s1 = front;", "        c.size = Put(&front, sizeof(front));"),
    ("                Surface src = c.s1, dst = c.s2;", """                Surface src, dst;
                std::memcpy(&src, b.bytes.data() + c.size, sizeof(src));
                std::memcpy(&dst, b.bytes.data() + c.size + sizeof(src), sizeof(dst));"""),
    ("                Surface front = c.s1;", """                Surface front;
                std::memcpy(&front, b.bytes.data() + c.size, sizeof(front));"""),
    ("c.vs = int32_t(cur_->vs.size());", "c.a = uint32_t(cur_->vs.size()) + 1;"),
    ("c.ps = int32_t(cur_->ps.size());", "c.b = uint32_t(cur_->ps.size()) + 1;"),
    ("c.vs < 0 && c.ps < 0", "!c.a && !c.b"),
    ("c.vs >= 0 || c.ps >= 0", "c.a || c.b"),
    ("if (c.vs >= 0) state_.vs = b.vs[size_t(c.vs)];", "if (c.a) state_.vs = b.vs[c.a - 1];"),
    ("if (c.ps >= 0) state_.ps = b.ps[size_t(c.ps)];", "if (c.b) state_.ps = b.ps[c.b - 1];"),
)


def runtime(path, text, edit):
    if path == "gpu/render_thread.cpp":
        for old, new in CHANGES:
            if text.count(old) != 1:
                raise ValueError("Recheck threaded command layout")
            text = edit(text, old, new)
    return text
