"""Reuse fixed matrices in the Deko renderer's persistent CPU draw scratch."""
from hashlib import sha256

INIT = "bool DekoBackend::Init(uint32_t width, uint32_t height) {\n"
BIND = "    transform_memo_.Retain(draw_scratch_.data);\n"
START = "    struct TransformMemo {\n"
EXTRA = """        // Compare the complete matrix arrays, including all signed zeros and NaN payloads.
        template<class Array>
        static bool Equal25(const Array& a, const void* b) {
            static_assert(sizeof(a) % 64 == 0);
#if defined(__GNUC__)
            using V = uint64_t __attribute__((vector_size(16)));
            auto diff = [&](unsigned i) {
                V x, y;
                std::memcpy(&x, reinterpret_cast<const uint8_t*>(&a) + i, 16);
                std::memcpy(&y, static_cast<const uint8_t*>(b) + i, 16);
                return x ^ y;
            };
            V d{};
            for (unsigned i = 0; i < sizeof(a); i += 64)
                d |= (diff(i) | diff(i + 16)) | (diff(i + 32) | diff(i + 48));
            return !(d[0] | d[1]);
#else
            return !std::memcmp(&a, b, sizeof(a));
#endif
        }
        // Begin(false) clears wvp but never wv, wvn or tm. Restore wvp
        // every time. Only the renderer-owned scratch may keep the tail.
        const DrawConstants* persistent = nullptr;
        void Retain(const DrawConstants& c) {
            persistent = &c;
            valid = false;
        }
"""
TR = "            const auto* tr = s.transforms.data();\n"
GUARD = """            if (persistent && persistent != &c) {
                persistent = nullptr;
                valid = false;
            }
"""
MATCH = """                !std::memcmp(camera, tr + kTsView, sizeof(camera)) &&
                !std::memcmp(texture, tr + kTsTexture0, sizeof(texture))) {"""
REUSE = """                Equal25(camera, tr + kTsView)) {
                const bool same = Equal25(texture, tr + kTsTexture0);
                if (persistent) {
                    if (!same) {
                        for (unsigned i = 0; i < 4; ++i)
                            Transpose(tr[kTsTexture0 + i].data(), c.tm[i]);
                        std::memcpy(texture, tr + kTsTexture0, sizeof(texture));
                    }
                    std::memcpy(c.wvp, wvp, sizeof(wvp));
                    return;
                }
                if (same) {"""
COPIES = """                std::memcpy(c.wvp, wvp, sizeof(wvp));
                std::memcpy(c.wv, wv, sizeof(wv));
                std::memcpy(c.wvn, wvn, sizeof(wvn));
                std::memcpy(c.tm, tm, sizeof(tm));
                return;
"""
SAVE = """            std::memcpy(wv, c.wv, sizeof(wv));
            std::memcpy(wvn, c.wvn, sizeof(wvn));
            std::memcpy(tm, c.tm, sizeof(tm));
"""
OPS = ((INIT, INIT + BIND), (START, START + EXTRA), (TR, TR + GUARD),
       (MATCH + "\n" + COPIES, REUSE + "\n" + "".join("    " + x for x in COPIES.splitlines(True)) +
        "                }\n"),
       (SAVE, "            if (!persistent) {\n" + "".join("    " + x for x in SAVE.splitlines(True)) +
        "            }\n"))


def check(text, start, end, expected):
    i = text.index(start)
    if sha256(text[i:text.index(end, i)].encode("ascii")).hexdigest() != expected:
        raise ValueError("Recheck matrix lifetime: " + start)


def deko(text, edit, reverse=False):
    applied = BIND in text
    if applied:
        for old, new in OPS:
            if text.count(new) != 1:
                raise ValueError("Unexpected retained matrix path")
            text = edit(text, new, old)
    check(text, START, "    } transform_memo_;",
          "59c2d0628f730693876c49b814b0f7183df7b98cdf6a19371a349357603efa40")
    check(text, "    struct DrawScratch {", "    } draw_scratch_;",
          "8a7b6e9603aab9a83c6c2cd22a7c05297c47ce8b469344c660ef6133be7e4702")
    if text.count("draw_scratch_.data") != 1 or text.count("transform_memo_.Fill(s, size, c);") != 1:
        raise ValueError("Recheck persistent destination")
    if not reverse:
        for old, new in OPS:
            if text.count(old) != 1:
                raise ValueError("Unexpected matrix anchor")
            text = edit(text, old, new)
    return text
