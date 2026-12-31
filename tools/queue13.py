"""Avoid a redundant raw texture group before complete header replacement."""
OLD = """            const size_t before = cur_->bytes.size();
            Delta(&sent_.textures, &s.textures, sizeof(s.textures));
            const bool keep = reuse && before == cur_->bytes.size();"""
NEW = """            auto& dst = sent_.textures;
            const auto& src = s.textures;
            bool keep = reuse;
            if (std::memcmp(&dst, &src, sizeof(src))) {
                keep = false;
                // With an adjacent live ring snapshot, every new nonzero
                // pointer is installed by its header below. A removal needs
                // the raw group because HeaderAt ignores null pointers.
                if (reuse && ring_ && (src[0] || !dst[0]) && (src[1] || !dst[1]) &&
                    (src[2] || !dst[2]) && (src[3] || !dst[3]))
                    dst = src;
                else
                    Delta(&dst, &src, sizeof(src));
            }
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC unroll 4
#endif"""

def runtime(path, text, edit):
    if path != "gpu/render_thread.cpp":
        return text
    if text.count(OLD) != 1:
        raise ValueError("Recheck texture snapshots")
    return edit(text, OLD, NEW)
