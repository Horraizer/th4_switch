"""Locate changed 64-byte wire pieces during the 512-byte state scan."""

ANCHOR = "using Clock = std::chrono::steady_clock;"
OLD = "                if (len >= 256 && Same(sent + off, now + off, len)) return true;"
NEW = """                if (len >= 256) {
                    if (len == 512) {
                        uint64_t mask = Changed512(sent + off, now + off);
                        while (mask) {
                            unsigned bit = unsigned(std::countr_zero(mask)) & ~7u;
                            size_t p = off + bit * 8;
                            Delta(sent + p, now + p, 64);
                            mask &= ~(uint64_t(255) << bit);
                        }
                        return true;
                    }
                    if (Same(sent + off, now + off, len)) return true;
                }"""
HELPER = """// One nonzero byte per changed piece, in wire order on little-endian hosts.
static uint64_t Changed512(const uint8_t* a, const uint8_t* b) {
    static_assert(std::endian::native == std::endian::little);
#ifdef __SWITCH__
    auto diff = [&](size_t i) { return veorq_u8(vld1q_u8(a+i), vld1q_u8(b+i)); };
    auto line = [&](size_t i) {
        return vorrq_u8(vorrq_u8(diff(i), diff(i+16)), vorrq_u8(diff(i+32), diff(i+48)));
    };
    auto pair = [](uint8x16_t x, uint8x16_t y) { return vpmaxq_u8(x,y); };
#else
    auto diff = [&](size_t i) {
        return _mm_xor_si128(_mm_loadu_si128(reinterpret_cast<const __m128i*>(a+i)),
                             _mm_loadu_si128(reinterpret_cast<const __m128i*>(b+i)));
    };
    auto line = [&](size_t i) {
        return _mm_or_si128(_mm_or_si128(diff(i),diff(i+16)),_mm_or_si128(diff(i+32),diff(i+48)));
    };
    // Signed saturation preserves zero vs nonzero for every 16-bit pattern.
    auto pair = [](__m128i x, __m128i y) { return _mm_packs_epi16(x,y); };
#endif
    auto half = [&](size_t i) {
        return pair(pair(line(i),line(i+64)),pair(line(i+128),line(i+192)));
    };
    auto v = pair(half(0),half(256));
#ifdef __SWITCH__
    return vgetq_lane_u64(vreinterpretq_u64_u8(vpmaxq_u8(v,v)),0);
#else
    return uint64_t(_mm_cvtsi128_si64(pair(v,v)));
#endif
}

"""

def overlay(text, edit):
    if text.count(ANCHOR) != 1 or text.count(OLD) != 1:
        raise ValueError("Recheck SendState range handling")
    return edit(edit(text, ANCHOR, HELPER + ANCHOR), OLD, NEW)
