"""Specialize the exact byte comparison used by deko's WholeChecks."""
ANCHOR = 'namespace gpu {\n\nnamespace {\n\n#include "gfx_common.h"'
CODE = """namespace thps {
// TU-local overload for WholeChecks. Accumulate every differing bit
// before crossing from vector registers to a scalar branch. A mismatch
// still enters the normal full hash and retry path.
#if defined(__GNUC__) && !defined(THPS_REFERENCE_COMPARE13)
static inline bool SnapshotEqual(uint8_t* a, const uint8_t* b, size_t n) {
    using V = uint64_t __attribute__((vector_size(16)));
    auto diff = [&](size_t i) {
        V x, y;
        std::memcpy(&x, a + i, sizeof(x));
        std::memcpy(&y, b + i, sizeof(y));
        return x ^ y;
    };
    V r0{}, r1{}, r2{}, r3{};
    while (n >= 256) {
        r0 |= diff(0) | diff(64) | diff(128) | diff(192);
        r1 |= diff(16) | diff(80) | diff(144) | diff(208);
        r2 |= diff(32) | diff(96) | diff(160) | diff(224);
        r3 |= diff(48) | diff(112) | diff(176) | diff(240);
        a += 256;
        b += 256;
        n -= 256;
    }
    V result = r0 | r1 | r2 | r3;
    return !(result[0] | result[1]) && (!n || !std::memcmp(a, b, n));
}
#endif
}  // namespace thps

"""


def deko(text, edit, reverse=False):
    if text.count(ANCHOR) != 1 or text.count(CODE) != text.count(CODE + ANCHOR):
        raise ValueError("Recheck deko texture comparison placement")
    if (CODE in text) != reverse:
        return text
    if reverse:
        return edit(text, CODE + ANCHOR, ANCHOR)
    return edit(text, ANCHOR, CODE + ANCHOR)
