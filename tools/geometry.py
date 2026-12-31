"""Capture index extrema and reuse byte-identical, batch-local vertex spans."""


def runtime(path, source, edit):
    def patch(old, new):
        nonlocal source
        source = edit(source, old, new)

    if path == "gpu/vertex.h":
        patch("struct StreamSpan {", """// Inverted limits mean no producer scan, including draws without copies.
struct IndexLimits {
    uint16_t lo = 1, hi = 0;
};
struct RecordedIndices {
    const uint8_t* data;
    uint32_t count;
    IndexLimits limits;
};
inline thread_local const RecordedIndices* recorded_indices = nullptr;

struct StreamSpan {""")
        patch("std::array<StreamSpan, 16>& out);",
              "std::array<StreamSpan, 16>& out, IndexLimits* limits = nullptr);")

    if path == "gpu/vertex.cpp":
        patch("std::array<StreamSpan, 16>& out) {",
              "std::array<StreamSpan, 16>& out, IndexLimits* limits) {\n    if (limits) *limits = {};")
        scan = "    if (ip) bounds = IndexRange(ip, count);"
        patch(scan + "\n    uint32_t first_vertex", """    if (ip) {
        bounds = IndexRange(ip, count);
        if (limits) *limits = {uint16_t(bounds.first), uint16_t(bounds.last)};
    }
    uint32_t first_vertex""")
        patch(scan + "\n    DrawRange d;", """    if (ip) {
        const auto* r = recorded_indices;
        if (r && r->data == ip && r->count == count && r->limits.lo <= r->limits.hi)
            bounds = {r->limits.lo, r->limits.hi};
        else
            bounds = IndexRange(ip, count);
    }
    DrawRange d;""")

    if path == "gpu/render_thread.cpp":
        patch("struct Cmd {\n    Op op;", "struct Cmd {\n    Op op;\n    IndexLimits limits{};")
        patch("        b->id = ++next_id_;", "        previous_span_ = {};\n        b->id = ++next_id_;")
        patch("    bool CopyVertices(const State& s, Cmd& c, const uint8_t* indices) {",
              """    std::array<SpanAt, 16> previous_span_{};
    bool CopyVertices(const State& s, Cmd& c) {""")
        patch("CopyVertices(s, c, indices)", "CopyVertices(s, c)")
        patch("        if (!DrawStreamSpans(s, c.a, c.b, c.c, indices, spans)) return false;",
              """        // This pointer is consumed before the next Put may relocate the vector.
        const auto* ip = c.d && c.c ? cur_->bytes.data() + c.data : nullptr;
        if (!DrawStreamSpans(s, c.a, c.b, c.c, ip, spans, &c.limits)) return false;""")
        patch("            at[i] = Put(kernel::HostPtr(spans[size_t(i)].from), spans[size_t(i)].bytes);",
              """            const auto& sp = spans[size_t(i)];
            auto& prev = previous_span_[size_t(i)];
            const void* src = kernel::HostPtr(sp.from);
            // Only offsets survive vector growth. A matching address alone is never enough.
            if (sp.from == prev.span.from && sp.bytes == prev.span.bytes &&
                !std::memcmp(src, cur_->bytes.data() + prev.at, sp.bytes)) {
                at[i] = prev.at;
                total -= sp.bytes;
            } else {
                at[i] = Put(src, sp.bytes);
                prev = {sp, at[i]};
            }""")
        patch("            case Op::Draw:\n                if (c.size) {",
              """            case Op::Draw: {
                // Also reuse the scan when the copy limit forced synchronous consumption.
                const RecordedIndices captured{c.d ? data : nullptr, c.c, c.limits};
                const auto* saved = recorded_indices;
                recorded_indices = &captured;
                if (c.size) {""")
        patch("                break;\n            case Op::Clear: inner_->Clear(",
              """                recorded_indices = saved;
                break;
            }
            case Op::Clear: inner_->Clear(""")
    return source
