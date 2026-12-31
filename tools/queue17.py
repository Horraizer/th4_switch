"""Specialize common state record sizes without changing the wire format."""
MERGE = "        if (tail && tail->op == Op::Lists && tail->a == prim && tail->c + count <= 4096 &&"
BOUNDARY = """        // Textured UP triangles previously drew separately. Preserve the
        // per-draw UV range used by deko3d to choose clamp versus wrap.
        const bool separate = prim == 5 && s.streams[0].stride != 16;
        if (!separate && tail && tail->op == Op::Lists && tail->a == prim && tail->c + count <= 4096 &&"""
OLD = "        std::memcpy(cur_->bytes.data() + at + 8, value, n);"
NEW = """        // Full register pieces, binding groups, strides and short tails.
        auto* dst = cur_->bytes.data() + at + 8;
        if (n == 64) std::memcpy(dst, value, 64);
        else if (n == 16) std::memcpy(dst, value, 16);
        else if (n == 4) std::memcpy(dst, value, 4);
        else if (n == 24) std::memcpy(dst, value, 24);
        else std::memcpy(dst, value, n);"""
COPY = "                        std::memcpy(s + head[0], p + 8, head[1]);"
FAST = """                        if (head[1] == 64) std::memcpy(s + lo, p + 8, 64);
                        else if (head[1] == 16) std::memcpy(s + lo, p + 8, 16);
                        else if (head[1] == 4) std::memcpy(s + lo, p + 8, 4);
                        else if (head[1] == 24) std::memcpy(s + lo, p + 8, 24);
                        else std::memcpy(s + lo, p + 8, head[1]);"""


def runtime(path, text, edit):
    if path != "gpu/render_thread.cpp":
        return text
    counts = tuple(text.count(k) for k in (OLD, COPY, MERGE, NEW, FAST, BOUNDARY))
    if counts == (0, 0, 0, 1, 1, 1):
        return text
    if counts != (1, 1, 1, 0, 0, 0):
        raise ValueError("Recheck queue state copies")
    text = edit(text, MERGE, BOUNDARY)
    return edit(edit(text, OLD, NEW), COPY, FAST)
