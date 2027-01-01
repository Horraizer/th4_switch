"""Keep the most common single-stream descriptor in the draw command."""
CMD = """    uint32_t data = 0, size = 0;  // bytes in Batch::bytes"""
PACKED = CMD + """
    // Op::Draw with a copy has a validated primitive 1..10. Bit 31
    // tags an inline immutable FVF span. Bits 8..24 store the byte
    // length (including 65536). The original draw started at zero.
    static constexpr uint32_t kInlineSpan = 1u << 31;"""
START = "                sp.bytes |= thps::kSavedSpan;"
SEND = """                // No separate mask or SpanAt for a complete stream
                // starting at its base. Keep index offsets and limits as
                // usual, even if this draw's indices needed a fresh copy.
                if (c.b == 0 && sp.from == sp.base) {
                    c.a |= Cmd::kInlineSpan | (sp.bytes << 8);
                    c.b = sp.base;
                    c.size = saved + 1;
                    ++perf_copied_;
                    return true;
                }
""" + START
LOAD = """                if (c.size) {
                    // the vertices as they were when the draw was made (CopyVertices' record)"""
READ = """                if (c.size && (c.a & Cmd::kInlineSpan)) {
                    const uint32_t n = (c.a & ~Cmd::kInlineSpan) >> 8;
                    auto& stream = replay_copies_[0];
                    stream = {{c.b, c.b, n}, b.geometry.Resolve(c.size - 1, n)};
                    UseStreamCopies(&replay_copies_);
                    inner_->Draw(state_, c.a & 255u, 0, c.c, c.d ? data : nullptr);
                    UseStreamCopies(nullptr);
                    stream = {};
                } else """ + LOAD.lstrip()
COMMENT = "Op::Draw with size != 0: its vertex copies' record at size - 1"
NOTE = "Draw size - 1 indexes geometry for inline spans, bytes for copy packets"
OPS = ((CMD, PACKED), (START, SEND), (LOAD, READ), (COMMENT, NOTE))


def runtime(path, text, edit):
    if path != "gpu/render_thread.cpp":
        return text
    for old, new in OPS:
        if text.count(old) != 1 or new in text:
            raise ValueError("Recheck draw packet layout")
        text = edit(text, old, new)
    return text
