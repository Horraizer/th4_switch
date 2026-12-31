"""Keep all register reads. Shorten the unchanged texture tail and small deltas."""

OLD_BLOCK = "Delta(sent + p, now + p, 64);"
NEW_BLOCK = "StoreDelta(sent + p, now + p, 64);  // Changed512 checked this piece"

OLD_TAIL = """                for (size_t p = off; p < off + len; p += 64)
                    Delta(sent + p, now + p, std::min<size_t>(64, off + len - p));"""
NEW_TAIL = """                if (len == 152) {
                    // Known wire cuts in the last RS/TSS range.
                    if (!Same(sent + off, now + off, 64))
                        StoreDelta(sent + off, now + off, 64);
                    if (!Same(sent + off + 64, now + off + 64, 64))
                        StoreDelta(sent + off + 64, now + off + 64, 64);
                    if (!Same(sent + off + 128, now + off + 128, 24))
                        StoreDelta(sent + off + 128, now + off + 128, 24);
                    return true;
                }
""" + OLD_TAIL

OLD_STORE = """        std::memcpy(sent, value, n);
        uint32_t head[2] = {uint32_t(At(sent_, field)), uint32_t(n)};"""
NEW_STORE = """        // Keep vector growth and variable-size copies off the common
        // equal 4/16 byte path. The offset is relative to the sent state.
        StoreDelta(sent, value, n);
    }

    void StoreDelta(const void* field, const void* value, size_t n) {
        uint8_t* sent = reinterpret_cast<uint8_t*>(&sent_) + At(sent_, field);
        std::memcpy(sent, value, n);
        uint32_t head[2] = {uint32_t(At(sent_, sent)), uint32_t(n)};"""

def runtime(path, text, edit):
    if path != "gpu/render_thread.cpp":
        return text
    for a, b in ((OLD_TAIL, NEW_TAIL), (OLD_BLOCK, NEW_BLOCK), (OLD_STORE, NEW_STORE)):
        if text.count(a) != 1:
            raise ValueError("Recheck queue deltas")
        text = edit(text, a, b)
    return text
