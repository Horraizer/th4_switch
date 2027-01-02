"""Specialize single 64-byte register updates and the common PSC prefix."""

PATH = "gpu/render_thread.cpp"
DEVICE = "    bool previous_device_ = false;\n"
LINE = """
    // Like Delta and StoreDelta for a single complete register piece.
    // Keep the fixed size visible through comparison, shadow update and
    // serialization. The generic writer still handles all other sizes.
    [[gnu::noinline]] void SendLine26(const uint8_t* now, size_t off) {
        auto* dst = reinterpret_cast<uint8_t*>(&sent_) + off;
        const auto* src = now + off;
        if (Same(dst, src, 64)) return;
        std::memcpy(dst, src, 64);
        auto& bytes = cur_->bytes;
        const size_t at = bytes.size();
        const uint32_t head[2] = {uint32_t(off), 64};
        bytes.resize(at + sizeof(head) + 64);
        auto* out = bytes.data() + at;
        std::memcpy(out, head, sizeof(head));
        std::memcpy(out + sizeof(head), src, 64);
    }
"""
TAIL = "                if (len == 152) {"
DISPATCH = """                if (len == 64) {
                    SendLine26(now, off);
                    return true;
                }
"""
GROUP = "        constexpr uint64_t hi = ~uint64_t(0) >> (63 - last % 64);\n"
PREFIX = """        if constexpr (Off == offsetof(State, psc) && Bytes == 512) {
            // SetPixelShaderConstant(0,src,4) marks the first 64 bytes.
            // PSC starts inside a dirty block. The first two bits can
            // affect only wire pieces 0 and 1. Require all seven later
            // bits clear, including the shared viewport block. Reset,
            // larger updates and the VSC-only boundary keep the old scan.
            static_assert(Off % 64 && first / 64 == last / 64 && last == first + 8);
            if ((g_state_dirty[first / 64] & lo & hi) == (uint64_t(3) << (first % 64))) {
#ifndef __SWITCH__
                if (audit_state_) {
                    audit_saved_ += Bytes - 128;
                    audit_checked_ += 128;
                }
#endif
                return visit(Off, 64) && visit(Off + 64, 64);
            }
        }
"""
OPS = ((DEVICE, DEVICE + LINE), (TAIL, DISPATCH + TAIL), (GROUP, GROUP + PREFIX))


def runtime(path, text, edit, reverse=False):
    if path != PATH:
        return text
    if any(text.count(a) != 1 for a, _ in OPS):
        raise ValueError("Unexpected register capture layout")
    installed = [text.count(b) for _, b in OPS]
    if installed == [1, 1, 1]:
        if reverse:
            for a, b in OPS:
                text = edit(text, b, a)
    elif installed == [0, 0, 0] and "SendLine26" not in text:
        if not reverse:
            for a, b in OPS:
                text = edit(text, a, b)
    else:
        raise ValueError("Incomplete state26 overlay")
    return text
