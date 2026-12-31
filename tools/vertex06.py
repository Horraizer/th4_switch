"""Record a single FVF span and its original wire record in one append."""


def runtime(path, source, edit):
    if path in ("gpu/vertex.h", "gpu/vertex.cpp"):
        # Derive the scalar form from the existing FVF range calculation.
        i = source.index("bool DrawStreamSpans(")
        header = path.endswith(".h")
        j = source.index(";" if header else "    // per stream: its stride", i)
        f = source[i:j].replace("DrawStreamSpans(", "DrawFvfSpan(")
        f = edit(f, "std::array<StreamSpan, 16>& out", "StreamSpan& sp")
        if header:
            return source[:i] + f + ";\n" + source[i:]
        f = edit(f, "    out.fill({});\n", "")
        f = edit(f, "        auto& sp = out[0];\n", "")
        return source[:i] + f + "    return false;\n}\n\n" + source[i:]
    if path != "gpu/render_thread.cpp":
        return source
    a = source.index("        std::array<StreamSpan, 16> spans;", source.index("    bool CopyVertices("))
    b = source.index("        if (!DrawStreamSpans(", a)
    source = edit(source, source[a:b], """        // The index snapshot can move on resize. Finish its scan first.
        const auto* ip = c.d && c.c ? cur_->bytes.data() + c.data : nullptr;
        if (!(s.vs_handle & 1)) {
            StreamSpan sp;
            if (!DrawFvfSpan(s, c.a, c.b, c.c, ip, sp, &c.limits) ||
                !sp.bytes || sp.bytes > kMaxCopy || uint64_t(sp.from) + sp.bytes > (1ull << 32) ||
                !mem::IsCommitted(sp.from) || !mem::IsCommitted(sp.from + sp.bytes - 1))
                return false;
            auto& dst = cur_->bytes;
            auto& prev = previous_span_[0];
            const void* src = kernel::HostPtr(sp.from);
            const bool reuse = sp.from == prev.span.from && sp.bytes == prev.span.bytes &&
                !std::memcmp(src, dst.data() + prev.at, sp.bytes);
            const size_t at = (dst.size() + 3) & ~size_t(3);
            const size_t record = reuse ? at : (at + sp.bytes + 3) & ~size_t(3);
            const uint32_t mask = 1;
            const SpanAt e{sp, reuse ? prev.at : uint32_t(at)};
            dst.resize(record + sizeof(mask) + sizeof(e));
            if (!reuse) {
                std::memcpy(dst.data() + at, src, sp.bytes);
                prev = e;
                perf_copied_bytes_ += sp.bytes;
            }
            std::memcpy(dst.data() + record, &mask, sizeof(mask));
            std::memcpy(dst.data() + record + sizeof(mask), &e, sizeof(e));
            c.size = uint32_t(record) + 1;
            ++perf_copied_;
            return true;
        }
        std::array<StreamSpan, 16> spans;
""")
    source = edit(source, "        const size_t streams = (s.vs_handle & 1) ? 16 : 1;",
                  "        constexpr size_t streams = 16;")
    anchor = "    std::array<SpanAt, 16> previous_span_{};"
    source = edit(source, anchor, anchor + """
    // Only the consumer touches this array. Clear populated slots after Draw.
    alignas(64) std::array<StreamCopy, 16> replay_copies_{};""")
    source = edit(source, "                    std::array<StreamCopy, 16> copies{};",
                  "                    auto& copies = replay_copies_;")
    return edit(source, "                    UseStreamCopies(nullptr);\n                } else {",
                """                    UseStreamCopies(nullptr);
                    for (uint32_t m = mask; m; m &= m - 1)
                        copies[size_t(std::countr_zero(m))] = {};
                } else {""")
