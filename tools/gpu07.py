"""Index the format table and retain the sampler states used by adjacent draws."""


def runtime(path, source, edit):
    if path != "gpu/texture.cpp":
        return source
    source = edit(source, "#include <algorithm>", "#include <algorithm>\n#include <array>")
    source = edit(source, "const Entry kFormats[]", "constexpr Entry kFormats[]")
    source = edit(source, """    for (auto& e : kFormats)
        if (e.id == f) return e.info;
    return kUnknown;""", """    // Keep the original FormatInfo objects, including the unknown sentinel.
    static constexpr auto table = [] {
        std::array<const FormatInfo*, 256> by_id{};
        for (const auto& e : kFormats)
            if (!by_id[e.id]) by_id[e.id] = &e.info;
        return by_id;
    }();
    return f < table.size() && table[f] ? *table[f] : kUnknown;""")
    return edit(source, """        d.linear = !Format(d.format).swizzled && !Format(d.format).compressed;
        d.pitch = d.width * Format(d.format).bits / 8;""", """        const auto& info = Format(d.format);
        d.linear = !info.swizzled && !info.compressed;
        d.pitch = d.width * info.bits / 8;""")


def deko(text, edit):
    a = text.index("    struct SamplerMemo {")
    b = text.index("    uint32_t linear_", a)
    text = edit(text, text[a:b], """    struct SamplerMemo {
        uint64_t gen = 0;
        uint32_t func = 0, aniso = 0, slot = 0;
        uint16_t levels = 0;
        uint8_t shadow = 0;
        bool valid = false;
        // StageSamplerMake reads AddressU through MaxAnisotropy, plus border.
        uint32_t tss[kTssMaxAnisotropy + 1]{}, border = 0;
    };
    // Clamp is derived from current UVs. Keep both results. Level collisions
    // always check the full count. Sampler slots live for the backend lifetime.
    SamplerMemo sampler_memo_[4][2][8];
""")
    start = text.index("    SamplerMemo& m = sampler_memo_[i];")
    end = text.index("    m.slot = StageSamplerMake(", start)
    return edit(text, text[start:end], """    const auto& tss = s.tss[size_t(i)];
    const uint32_t levels = stages.levels[i], func = s.rs[kRsShadowFunc], aniso = app::Get().aniso;
    const uint8_t shadow = stages.info[i].shadow;
    SamplerMemo& m = sampler_memo_[i][clamp][levels & 7];
    if (m.valid && m.levels == levels && m.func == func && m.aniso == aniso && m.shadow == shadow) {
        if (gen && m.gen == gen) return m.slot;
        if (m.border == tss[kTssBorderColor] && !std::memcmp(m.tss, tss.data(), sizeof(m.tss))) {
            m.gen = gen;
            return m.slot;
        }
    }
    m.gen = gen;
    m.valid = levels <= 65535;
    m.levels = uint16_t(levels);
    m.func = func;
    m.aniso = aniso;
    m.shadow = shadow;
    m.border = tss[kTssBorderColor];
    std::memcpy(m.tss, tss.data(), sizeof(m.tss));
""")
