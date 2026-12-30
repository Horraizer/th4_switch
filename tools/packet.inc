// BEGIN QUADLIST, a single non-incrementing INLINE_ARRAY, END.
// Keep split arrays and other primitives on the regular ordered parser.
bool QuadPacket(uint32_t& p, uint32_t end, bool library, bool recovery = false) {
    if (end - p < 20 || R32(p) != 0x417FC || R32(p + 4) != 8) return false;
    const uint32_t header = R32(p + 8);
    const uint32_t words = (header >> 18) & 0x7FF;
    if ((header & ~0x1FFC0000u) != 0x40001818u || !words || (recovery && words < 16)) return false;
    const uint32_t bytes = words * 4;
    if (bytes > end - p - 20) return false;
    const uint32_t tail = p + 12 + bytes;
    if (R32(tail) != 0x417FC || R32(tail + 4) != 0) return false;
    uint32_t stride = VertexBytes();
    if (!stride || bytes % stride) {
        if (!library || words < 17 || bytes % 16 || (recovery && stride)) return false;
        stride = 16; // retain the library scanner's fallback for unknown formats
    }
    if (recovery && (bytes / stride) % 4) return false;
    DrawUp(8, bytes / stride, HostPtr(p + 12), stride);
    p = tail + 8;
    return true;
}

// A validated END restores alignment. Resume ordinary command decoding
// immediately: intervening state, reports and split arrays remain ordered.
bool RecoverQuad(uint32_t& p, uint32_t end) {
    g_im_prim = g_im_mask = 0;
    g_im_vertices.clear();
    g_im_inline.clear();
    while (end - p >= 20) {
        if (QuadPacket(p, end, true, true)) return true;
        p += 4;
    }
    return false;
}
