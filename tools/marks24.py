"""Group unchanged handles, preserving the interleaved resource history."""
PATH = "gpu/render_thread.cpp"
BEFORE = """        for (size_t i = 0; i < 4; ++i) {
            mark(i, s.textures[i]);
            mark(4 + i, s.palettes[i]);
        }
"""
AFTER = """        // Texture 0 often changes alone. Compare the four palettes as
        // one group. A palette change needs the original interleaving,
        // since two handles may promote or evict one another in Use.
        static_assert(sizeof(s.textures) == 16 && sizeof(s.palettes) == 16);
        mark(0, s.textures[0]);
        if (!__builtin_memcmp(s.palettes.data(), used_.data() + 4, 16)) [[likely]] {
            mark(1, s.textures[1]);
            if (__builtin_memcmp(s.textures.data() + 2, used_.data() + 2, 8)) {
                mark(2, s.textures[2]);
                mark(3, s.textures[3]);
            }
        } else {
            mark(4, s.palettes[0]);
            for (size_t i = 1; i < 4; ++i) {
                mark(i, s.textures[i]);
                mark(4 + i, s.palettes[i]);
            }
        }
"""
TAIL = "        mark(8, s.streams[0].vb);"


def runtime(path, text, edit, reverse=False):
    if path != PATH:
        return text
    a = text.index("    void TrackDraw(")
    b = text.index("        Written(s.rt);", a)
    block = text[a:b]
    if "used_.fill(0);" not in block or "used_[i] = h;" not in block:
        raise ValueError("Unexpected resource mark logic")
    for source, target in ((BEFORE, AFTER), (AFTER, BEFORE)):
        if block.count(source + TAIL) == 1 and text.count(source + TAIL) == 1:
            if reverse == (source == BEFORE):
                return text
            return edit(text, source + TAIL, target + TAIL)
    raise ValueError("Unexpected draw bindings")
