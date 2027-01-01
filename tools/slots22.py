"""Only restore texture fields whose own pointers changed, on adjacent sends."""
import queue13

PRIOR = queue13.NEW + """
            for (size_t i = 0; i < 4; i++) HeaderAt(&sent_.textures[i], s.textures[i], i, keep);"""
NEXT = """            auto& dst = sent_.textures;
            const auto& src = s.textures;
            if (reuse && ring_) {
                // Each live field retains its own ring address. A removed
                // field gets a single zero. A new binding always gets a
                // record, even after A -> null -> A with identical bytes.
                // Re-read all live headers, including unchanged pointers.
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC unroll 4
#endif
                for (size_t i = 0; i < 4; i++) {
                    if (src[i]) {
                        const bool keep = dst[i] == src[i];
                        dst[i] = src[i];
                        HeaderAt(&dst[i], src[i], i, keep);
                    } else if (dst[i]) {
                        StoreDelta(&dst[i], &src[i], sizeof(src[i]));
                    }
                }
            } else {
                Delta(&dst, &src, sizeof(src));
                for (size_t i = 0; i < 4; i++) HeaderAt(&dst[i], src[i], i, false);
            }"""


def runtime(path, text, edit):
    if path != "gpu/render_thread.cpp":
        return text
    if text.count(PRIOR) != 1 or NEXT in text:
        raise ValueError("Recheck texture field reuse")
    return edit(text, PRIOR, NEXT)
