"""Find the index bounds from the exact bytes stored in the draw batch."""


def runtime(path, source, edit):
    if path != "gpu/render_thread.cpp":
        return source
    source = edit(source, """        if (indices) {
            c.d = 1;
            c.data = Put(indices, size_t(count) * 2);
        }
""", "")
    source = edit(source, "        bool copied = copy && CopyVertices(s, c);",
                  "        bool copied = CaptureGeometry(s, c, indices, copy);")
    a = source.index("    bool CopyVertices(const State& s, Cmd& c) {")
    b = source.index("        if (!(s.vs_handle & 1))", a)
    source = edit(source, source[a:b], """    // One guest load feeds both the snapshot and the unsigned range.
    void PutIndices(Cmd& c, const uint8_t* src) {
        auto& bytes = cur_->bytes;
        const size_t at = (bytes.size() + 3) & ~size_t(3);
        bytes.resize(at + size_t(c.c) * 2);
        c.data = uint32_t(at);
        auto* dst = bytes.data() + at;
        uint16_t lo = 0xffff, hi = 0;
        size_t i = 0;
#ifdef __SWITCH__
        if (c.c >= 8) {
            uint16x8_t low = vdupq_n_u16(0xffff), high = vdupq_n_u16(0);
            for (; i + 8 <= c.c; i += 8) {
                const auto data = vld1q_u8(src + 2*i);
                vst1q_u8(dst + 2*i, data);
                const auto v = vreinterpretq_u16_u8(data);
                low = vminq_u16(low, v);
                high = vmaxq_u16(high, v);
            }
            lo = vminvq_u16(low);
            hi = vmaxvq_u16(high);
        }
#endif
        for (; i < c.c; ++i) {
            uint16_t v;
            std::memcpy(&v, src + 2*i, 2);
            std::memcpy(dst + 2*i, &v, 2);
            lo = std::min(lo, v);
            hi = std::max(hi, v);
        }
        c.limits = {lo, hi};
    }

    bool CaptureGeometry(const State& s, Cmd& c, const uint8_t* indices, bool copy) {
        const bool bounded = indices && copy && c.c;
        if (indices) {
            c.d = 1;
            if (bounded) PutIndices(c, indices);
            else c.data = Put(indices, size_t(c.c) * 2);
        }
        return copy && CopyVertices(s, c, bounded);
    }

    bool CopyVertices(const State& s, Cmd& c, bool bounded = false) {
        constexpr uint32_t kMaxCopy = 1u << 20;
        // A bounded snapshot already names the complete contiguous vertex
        // interval. Keep the original count and indices for draw replay.
        const auto* ip = !bounded && c.d && c.c ? cur_->bytes.data() + c.data : nullptr;
        const uint32_t first = bounded ? s.base_vertex + c.limits.lo : c.b;
        const uint32_t span = bounded ? uint32_t(c.limits.hi) - c.limits.lo + 1 : c.c;
        auto* limits = bounded ? nullptr : &c.limits;
""")
    for out in ("sp", "spans"):
        source = edit(source, f"s, c.a, c.b, c.c, ip, {out}, &c.limits",
                      f"s, c.a, first, span, ip, {out}, limits")
    return source
