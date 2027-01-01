"""Visit only enabled attributes and check packed UV pairs on cache misses."""
REGS = """    for (int r = 0; r < 16; r++) {
        const VertexElement& e = a.elements[size_t(r)];
        if (!(a.regs >> r & 1) || e.format != DXGI_FORMAT_R32G32_FLOAT) continue;"""
BITS = """    for (unsigned mask = a.regs; mask; mask &= mask - 1) {
#if defined(__GNUC__)
        const auto& e = a.elements[__builtin_ctz(mask)];
#else
        unsigned r = 0;
        while (!(mask & (1u << r))) ++r;
        const auto& e = a.elements[r];
#endif
        if (e.format != DXGI_FORMAT_R32G32_FLOAT) continue;"""
LOOP = """        for (uint32_t v = 0; v < a.vertex_count; v++) {
            float uv[2];"""
PAIR = """        uint32_t v = 0;
        // Gather just U and V. A short or unusual layout uses the original
        // one-vertex loop, including its first-invalid early return.
#if defined(__GNUC__)
        if (e.offset + 8u <= vb.stride) {
            using UV = float __attribute__((vector_size(8)));
            const size_t step = vb.stride;
            for (; v + 4 <= a.vertex_count; v += 4) {
                const auto* p = vb.src + size_t(v) * step + e.offset;
                auto inside = [=](unsigned i) {
                    UV pair;
                    std::memcpy(&pair, p + i * step, sizeof(pair));
                    return (pair >= kLo) & (pair <= kHi);
                };
                auto ok = inside(0) & inside(1) & inside(2) & inside(3);
                if (!(ok[0] & ok[1])) return false;
            }
        }
#endif
        for (; v < a.vertex_count; v++) {
            float uv[2];"""


def common(text, edit, reverse=False):
    applied = BITS in text
    for a, b in ((REGS, BITS), (LOOP, PAIR)):
        if (text.count(a), text.count(b)) != (int(not applied), int(applied)):
            raise ValueError("Recheck UnitTexcoords")
    if applied != reverse:
        return text
    for a, b in ((REGS, BITS), (LOOP, PAIR)):
        text = edit(text, b, a) if reverse else edit(text, a, b)
    return text
