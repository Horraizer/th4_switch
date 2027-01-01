"""Specialize the hot 64-byte register pieces and the 24-byte RS/TSS tail."""

PATH = "gpu/render_thread.cpp"
HEAD = "bool Same(const uint8_t* a, const uint8_t* b, size_t n) {\n"
FAST = """    // All bytes still participate, including unmarked writes. In the
    // 24-byte tail the two 16-byte reads overlap by eight bytes.
#ifdef __SWITCH__
    auto xor23 = [&](size_t i) { return veorq_u8(vld1q_u8(a+i), vld1q_u8(b+i)); };
    if (n == 64) {
        auto x = vorrq_u8(xor23(0), xor23(16));
        auto y = vorrq_u8(xor23(32), xor23(48));
        return vmaxvq_u8(vorrq_u8(x,y)) == 0;
    }
    if (n == 24) return vmaxvq_u8(vorrq_u8(xor23(0), xor23(8))) == 0;
#else
    auto xor23 = [&](size_t i) {
        return _mm_xor_si128(_mm_loadu_si128(reinterpret_cast<const __m128i*>(a+i)),
                             _mm_loadu_si128(reinterpret_cast<const __m128i*>(b+i)));
    };
    if (n == 64) {
        auto x = _mm_or_si128(xor23(0), xor23(16));
        auto y = _mm_or_si128(xor23(32), xor23(48));
        auto v = _mm_or_si128(x,y);
        return _mm_testz_si128(v,v);
    }
    if (n == 24) {
        auto v = _mm_or_si128(xor23(0), xor23(8));
        return _mm_testz_si128(v,v);
    }
#endif
"""

ANCHOR = HEAD + "    size_t i = 0;\n"
PATCHED = HEAD + FAST + "    size_t i = 0;\n"


def runtime(path, text, edit, reverse=False):
    if path != PATH:
        return text
    if text.count(HEAD) != 1:
        raise ValueError("Check state comparison signature")
    if text.count(PATCHED) == 1:
        return edit(text, PATCHED, ANCHOR) if reverse else text
    if text.count(ANCHOR) != 1 or "xor23" in text:
        raise ValueError("Check state comparison layout")
    return text if reverse else edit(text, ANCHOR, PATCHED)
