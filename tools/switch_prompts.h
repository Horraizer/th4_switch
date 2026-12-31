#pragma once

#include <cstddef>
#include <cstdint>
#include <cstring>

namespace thps {
// Original monochrome signs for the ten controller glyphs. Retain the
// title's advance, baseline, colour palette and D-pad direction artwork.
struct Prompt { int x, y, w, h; const char* label; };
inline constexpr Prompt kPrompts[] = {
    {1, 1, 22, 21, "X"}, {24, 1, 21, 22, "Y"}, {46, 1, 22, 22, "A"}, {69, 1, 21, 21, "B"},
    {197, 1, 56, 15, "+"}, {1, 30, 49, 15, "-"},
    {141, 30, 18, 22, "ZL"}, {160, 30, 18, 22, "ZR"},
    {179, 30, 23, 22, "L"}, {203, 30, 23, 22, "R"}
};

inline bool Glyph(char c, int x, int y) {
    if (x < 0 || x >= 5 || y < 0 || y >= 7) return false;
    static constexpr uint8_t rows[][7] = {
        {14,17,17,31,17,17,17}, {30,17,17,30,17,17,30},
        {17,17,10,4,10,17,17}, {17,17,10,4,4,4,4},
        {16,16,16,16,16,16,31}, {30,17,17,30,20,18,17},
        {31,1,2,4,8,16,31}
    };
    constexpr char names[] = "ABXYLRZ";
    for (int i = 0; names[i]; ++i) if (names[i] == c) return rows[i][y] & (16 >> x);
    return false;
}

inline uint8_t Icon(const Prompt& key, int x, int y) {
    // Palette entries in this specific indexed font. The outer ink remains
    // legible on snow, bright menu panels and dark surfaces.
    constexpr uint8_t paper = 61, ink = 248, edge = 253;
    const int cx = key.w / 2, cy = key.h / 2;
    const int u = x - cx, v = y - cy;
    const char a = key.label[0];
    if (a == '+' || a == '-') {
        if (u < -11 || u > 11) return 0;
        if (v < -5 || v > 5 || u < -9 || u > 9) return edge;
        return ((u >= -6 && u <= 6 && v >= -1 && v <= 1) ||
                (a == '+' && v >= -4 && v <= 4 && u >= -1 && u <= 1)) ? ink : paper;
    }
    const bool pair = key.label[1] != 0;
    const bool shoulder = pair || a == 'L' || a == 'R';
    if (shoulder) {
        if (v < -9 || v > 9 || ((v < -7 || v > 7) && (x < 2 || x >= key.w-2))) return 0;
        if (v < -7 || v > 7 || x < 2 || x >= key.w-2) return edge;
    } else {
        const int d = u*u + v*v;
        if (d > 107) return 0;
        if (d > 80) return edge;
    }
    if (pair) {
        if (v < -6 || v >= 6 || x < 2 || x >= 16) return paper;
        const int col = (x-2) % 8;
        if (col >= 6) return paper;
        return Glyph(key.label[(x-2)/8], col*5/6, (v+6)*7/12) ? ink : paper;
    }
    if (v < -6 || v > 6 || u < -4 || u > 4) return paper;
    return Glyph(a, (u+4)*5/9, (v+6)*7/13) ? ink : paper;
}

inline bool SwitchPrompts(uint8_t* pixels, size_t length) {
    if (!pixels || length != 256*64) return false;
    uint64_t signature = 14695981039346656037ull;
    for (size_t i=0; i<length; ++i) signature = (signature ^ pixels[i]) * 1099511628211ull;
    if (signature != 0x67e583676058512bull) return false;
    for (const Prompt& key : kPrompts)
        for (int y=0; y<key.h; ++y)
            for (int x=0; x<key.w; ++x)
                pixels[(key.y+y)*256 + key.x+x] = Icon(key,x,y);
    return true;
}
// Replace QB button hints in place. Preserve all token and branch offsets.
// Only touch the stock, decompressed English tables matching this title.
inline bool PromptText(uint8_t* data, size_t length) {
    if (!data) return false;
    struct Table { size_t bytes; uint64_t id; };
    constexpr Table tables[] = {
        {2833, 0x7a5915ea720e1c84ull},  // compmenu
        {3395, 0x17b43432b72ff3fcull},  // statsmenu
        {4695, 0x623e51020fad31ffull},  // helper_text
        {14560, 0xa9468f68168ad6ceull}, // minigame_basketball
        {7404, 0x24000f094b391887ull},  // minigame_bet
        {25430, 0x2dd426cc44583ff7ull}, // skutils
        {20194, 0x0f672f0447b49ba7ull}  // netmessages
    };
    for (const auto& t : tables) {
        if (length != t.bytes) continue;
        uint64_t id = 14695981039346656037ull;
        for (size_t i=0; i<length; ++i) id = (id ^ data[i]) * 1099511628211ull;
        if (id != t.id) return false;
        // A single letter replaces a literal word. Keep spaces at the
        // end of the original string, never inside the spoken message.
        auto shorten = [&](size_t at, size_t word, char sign) {
            size_t end = at + word;
            while (end < length && data[end]) ++end;
            data[at] = sign;
            std::memmove(data + at + 1, data + at + word, end - at - word);
            std::memset(data + end - word + 1, ' ', word - 1);
        };
        switch (length) {
            case 2833: data[1565] = 'B'; break;
            case 3395: data[2032] = 'B'; break;
            case 4695:
                // Career Options uses generic_helper_text. Draw both hints in
                // the menu font so the tiny scaled icon cannot obscure A vs B.
                std::memcpy(data + 1010, "(A)", 3);  // \m1 = Back
                std::memcpy(data + 1039, "(B)", 3);  // \m0 = Accept
                break;
            case 14560: data[2270] = 'B'; break;
            case 7404:
                shorten(2002, 6, 'A');
                shorten(1973, 6, 'Y');
                break;
            case 25430:
                shorten(12849, 5, '+');
                shorten(12973, 5, '+');
                break;
            case 20194:
                shorten(4300, 5, '+');
                shorten(4385, 5, '+');
                data[10886] = 'B';
                data[10955] = 'B';
                break;
        }
        return true;
    }
    return false;
}
}  // namespace thps
