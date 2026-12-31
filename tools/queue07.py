"""Use fixed-width resource reads and comparisons for small queue deltas."""

def runtime(path, source, edit):
    if path != "gpu/render_thread.cpp":
        return source
    a = source.index("    void Snapshot(")
    b = source.index("    // a snapshot in the batch", a)
    if source[a:b].count("kernel::R32(header) & 0x70000") != 1:
        raise ValueError("Recheck the resource header layout")
    source = edit(source, source[a:b], """    void Snapshot(uint32_t header, uint8_t (&rec)[4 + kHeaderBytes]) {
        const auto h = ReadHeader(header);
        std::memcpy(rec, &h, sizeof(h));
    }
    struct HeaderWords {
        uint32_t address, common;
        uint64_t data_lock, format_size;
        bool operator==(const HeaderWords&) const = default;
    };
    static_assert(sizeof(HeaderWords) == 4 + kHeaderBytes && kHeaderBytes == 20);
    static HeaderWords ReadHeader(uint32_t header) {
        HeaderWords h{header, 0, 0, 0};
        if (!header) return h;
        const auto* p = static_cast<const uint8_t*>(kernel::HostPtr(header));
        std::memcpy(&h.common, p, 4);
        std::memcpy(&h.data_lock, p + 4, 8);
        // Twelve-byte buffers and palettes may end at the last mapped byte.
        const uint32_t type = h.common & 0x70000;
        if (type >= 0x20000 && type != 0x30000) std::memcpy(&h.format_size, p + 12, 8);
        return h;
    }
""")
    source = edit(source, "uint8_t last_headers_[kHeaderCount][4 + kHeaderBytes]{};",
                  "HeaderWords last_headers_[kHeaderCount]{};")
    source = edit(source, """        if (!header || !ring_) return;
        uint8_t rec[4 + kHeaderBytes];
        Snapshot(header, rec);
        if (reuse && !std::memcmp(rec, last_headers_[slot], sizeof(rec))) {""",
                  """        if (header && ring_) EmitHeader(field, header, slot, reuse);
    }
    void EmitHeader(const void* field, uint32_t header, size_t slot, bool reuse) {
        const auto rec = ReadHeader(header);
        if (reuse && rec == last_headers_[slot]) {""")
    source = edit(source, "std::memcpy(last_headers_[slot], rec, sizeof(rec));",
                  "last_headers_[slot] = rec;")
    source = edit(source, "        if (Same(sent, static_cast<const uint8_t*>(value), n)) return;",
                  """        // Texture/palette groups, targets, FVF and stream stride.
        if (n == 16) {
            if (!std::memcmp(sent, value, 16)) return;
        } else if (n == 4) {
            if (!std::memcmp(sent, value, 4)) return;
        } else if (Same(sent, static_cast<const uint8_t*>(value), n)) return;""")
    return edit(source, "std::memcpy(cur_->bytes.data() + at + 8, rec, sizeof(rec));",
                "std::memcpy(cur_->bytes.data() + at + 8, &rec, sizeof(rec));")
