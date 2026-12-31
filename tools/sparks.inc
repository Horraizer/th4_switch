// The glow ribbon uses one or more non-incrementing INLINE_ARRAY blocks.
// Validate the full packet before consuming it. A single block can be
// handed to the queue directly. Join split runs in bulk, without sending
// each vertex component through the general method decoder.
bool RibbonPacket(uint32_t& p, uint32_t end) {
    if (end - p < 20 || R32(p) != 0x417FC || R32(p + 4) != 5 ||
        g_state.vs_handle != 0x42) return false;
    uint32_t pos = p + 8, words = 0, runs = 0;
    while (end - pos >= 12) {
        const uint32_t header = R32(pos);
        if ((header & ~0x1FFC0000u) != 0x40001818u) break;
        const uint32_t n = (header >> 18) & 0x7FF;
        if (!n || n > (end - pos - 12) / 4) return false;
        pos += 4 + n * 4;
        words += n;
        ++runs;
    }
    if (!words || words % 12 || words > 4096 * 4 || R32(pos) != 0x417FC || R32(pos + 4)) return false;
    const void* vertices = HostPtr(p + 12);
    if (runs > 1) {
        g_im_inline.clear();
        g_im_inline.reserve(words);
        for (uint32_t i = p + 8; i < pos;) {
            const uint32_t n = (R32(i) >> 18) & 0x7FF;
            const auto* src = reinterpret_cast<const uint32_t*>(HostPtr(i + 4));
            g_im_inline.insert(g_im_inline.end(), src, src + n);
            i += 4 + n * 4;
        }
        vertices = g_im_inline.data();
    }
    DrawUp(5, words / 4, vertices, 16);
    g_im_inline.clear();
    p = pos + 8;
    return true;
}
