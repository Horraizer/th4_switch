"""Group unchanged palette and target checks without trusting guest addresses."""
PALETTE = """        if (read_palettes) {
            const size_t before = cur_->bytes.size();
            Delta(&sent_.palettes, &s.palettes, sizeof(s.palettes));
            const bool keep = reuse && before == cur_->bytes.size();
            for (size_t i = 0; i < 4; i++) HeaderAt(&sent_.palettes[i], s.palettes[i], 4+i, keep);
        }"""
TARGET = """        if (read_targets) {
            const size_t before = cur_->bytes.size();
            Delta(&sent_.rt, &s.rt, sizeof(s.rt));
            Delta(&sent_.zs, &s.zs, sizeof(s.zs));
            const bool keep = reuse && before == cur_->bytes.size();
            HeaderAt(&sent_.rt.header, s.rt.header, 24, keep);
            HeaderAt(&sent_.zs.header, s.zs.header, 25, keep);
        }"""
ANCHOR = "    HeaderWords last_headers_[kHeaderCount]{};"
GROUPS = ANCHOR + """
    // The guest mapping and ring are fixed for the life of this backend.
    // Retain translations only, never assume live header bytes are stable.
    const uint8_t* palette24_[3]{};
    const uint8_t* target24_[2]{};

    static uint64_t Check12(const uint8_t* p, const HeaderWords& h) {
        uint32_t common;
        uint64_t data;
        std::memcpy(&common, p, 4);
        std::memcpy(&data, p + 4, 8);
        return (h.common ^ common) | (h.data_lock ^ data);
    }
    bool SamePalettes24(const State& s) const {
        if (!palette24_[0] || std::memcmp(&sent_.palettes, &s.palettes, sizeof(s.palettes))) return false;
        return !(Check12(palette24_[0], last_headers_[4]) |
                 Check12(palette24_[1], last_headers_[5]) |
                 Check12(palette24_[2], last_headers_[6]));
    }
    bool SameTargets24(const State& s) const {
        if (!target24_[0] || std::memcmp(&sent_.rt, &s.rt, sizeof(s.rt)) ||
            std::memcmp(&sent_.zs, &s.zs, sizeof(s.zs))) return false;
        // Check both common words before accessing either long tail.
        // A recycled address may now contain only a 12-byte resource.
        if (Check12(target24_[0], last_headers_[24]) |
            Check12(target24_[1], last_headers_[25])) return false;
        uint64_t rt, zs;
        std::memcpy(&rt, target24_[0] + 12, 8);
        std::memcpy(&zs, target24_[1] + 12, 8);
        return !((rt ^ last_headers_[24].format_size) | (zs ^ last_headers_[25].format_size));
    }
"""
NEXT_PAL = """        if (read_palettes && reuse && ring_ && SamePalettes24(s)) {
#ifndef __SWITCH__
            if (audit_state_) cur_->expected.back().skipped += 3;
#endif
        } else if (read_palettes) {
""" + PALETTE.split("\n",1)[1].rsplit("        }",1)[0] + """            const auto& p = s.palettes;
            palette24_[0] = nullptr;
            if (ring_ && p[0] && p[1] && p[2] && !p[3] &&
                (last_headers_[4].common & 0x70000u) == 0x30000u &&
                (last_headers_[5].common & 0x70000u) == 0x30000u &&
                (last_headers_[6].common & 0x70000u) == 0x30000u) {
                for (unsigned i = 0; i < 3; ++i)
                    palette24_[i] = static_cast<const uint8_t*>(kernel::HostPtr(p[i]));
            }
        }"""
NEXT_RT = """        if (read_targets && reuse && ring_ && SameTargets24(s)) {
#ifndef __SWITCH__
            if (audit_state_) cur_->expected.back().skipped += 2;
#endif
        } else if (read_targets) {
""" + TARGET.split("\n",1)[1].rsplit("        }",1)[0] + """            target24_[0] = nullptr;
            if (ring_ && s.rt.header && s.zs.header &&
                (last_headers_[24].common & 0x70000u) == 0x50000u &&
                (last_headers_[25].common & 0x70000u) == 0x50000u) {
                target24_[0] = static_cast<const uint8_t*>(kernel::HostPtr(s.rt.header));
                target24_[1] = static_cast<const uint8_t*>(kernel::HostPtr(s.zs.header));
            }
        }"""
OPS = ((ANCHOR, GROUPS), (PALETTE, NEXT_PAL), (TARGET, NEXT_RT))


def runtime(path, text, edit):
    if path != "gpu/render_thread.cpp":
        return text
    for before, after in OPS:
        if text.count(before) != 1 or after in text:
            raise ValueError("Recheck resource group lifetime")
        text = edit(text, before, after)
    return text
