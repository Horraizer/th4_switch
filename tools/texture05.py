"""Reuse texture metadata and avoid work on inactive stages."""


def deko(s, edit):
    s = edit(s, '#include "host.h"', '#include <optional>\n#include "host.h"')
    s = edit(s, "    thps::GuestWrites writes;", "    thps::GuestWrites writes;\n    uint32_t guest_size = 0;")
    s = edit(s, "    tx.d = d;", "    tx.d = d;\n    tx.guest_size = TotalSize(d);")
    s = edit(s, """    uint32_t total = 0;
    auto size = [&] { if (!total) total = TotalSize(d); return total; };""", """    // SameTexture excludes linear. Keep the original size for its own layout.
    const uint32_t total = t.d.linear == d.linear ? t.guest_size : TotalSize(d);""")
    s = edit(s, "std::min<uint32_t>(size(), 1024)", "std::min<uint32_t>(total, 1024)")
    s = edit(s, "sig_bytes_ += size() <= 65536", "sig_bytes_ += total <= 65536")
    s = edit(s, """    StagePalette palette;
    ReadStagePalette(s, stage, d, palette);""", """    static constexpr StagePalette empty{};
    std::optional<StagePalette> p8;
    if (d.format == 0x0B && s.palettes[size_t(stage)])
        ReadStagePalette(s, stage, d, p8.emplace());
    const StagePalette& palette = p8 ? *p8 : empty;""")
    s = edit(s, """            !std::memcmp(m.words, words, sizeof(words))) {
            stages.view[i] = m.view;""", """            (!header || !std::memcmp(m.words, words, sizeof(words)))) {
            // Fresh DrawTextures already has the empty stage defaults.
            if (!header) {
                stages.fmt[i] = kBgra;
                stage_img_[i] = nullptr;
                stage_memo_hits_++;
                continue;
            }
            stages.view[i] = m.view;""")
    return s


def upload(s, edit):
    """Copy packed levels in one pass. Keep the row path for padding."""
    begin = s.index("            for (uint32_t z = 0;", s.index("void DekoBackend::UploadTexture("))
    end = s.index("            DkImageView v;", begin)
    rows = s[begin:end]
    return direct(edit(s, rows, """            if (pitch == row && src_rows == rows && px.size() == row * rows * md) {
                std::memcpy(u.cpu, px.data(), px.size());
            } else {
""" + "".join("    " + line for line in rows.splitlines(True)) + "            }\n"), edit)


def direct(text, edit):
    """Skip the CPU scratch vector for direct block transfers."""
    a = text.index("void DekoBackend::UploadTexture(")
    b = text.index("            DkImageView v;", a)
    code = text[a:b]
    code = edit(code, """            uint32_t pitch;
            DecodeLevel(d, l, f, p, colours, px, pitch);
""", "")
    i = code.index("            size_t src_rows =")
    slow = "\n".join("    " + line for line in code[i:].splitlines())
    return text[:a] + code[:i] + """            Upload u{};
            // DecodeLevel copies BC blocks verbatim. Keep its snapshot before
            // Reserve if opening work or submitting a full ring is possible.
            const size_t bytes = size_t(row) * rows;
            if (bc && !d.linear && !d.cube && d.depth == 1 && tx.img.d == 1 &&
                d.width == tx.img.w && d.height == tx.img.h && fi.bits == block &&
                bytes + 255 <= core_.UploadFree()) {
                u = Reserve(uint32_t(bytes), 256);
                if (!u) continue;
                std::memcpy(u.cpu, p + LevelOffset(d, l), bytes);
            } else {
                uint32_t pitch;
                DecodeLevel(d, l, f, p, colours, px, pitch);
""" + edit(slow, "Upload u = Reserve(", "u = Reserve(") + """
            }
""" + text[b:]
