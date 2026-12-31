"""Verify Career Options, the Xbox button font and the 16:9 HUD viewport."""
from pathlib import Path
import os
import struct
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
game = next(Path("work/input").glob("*/default.xbe")).parent
font = (game / "data/fonts/ButtonsXbox.fnt.xbx").read_bytes()
if len(font) != 17660:
    raise SystemExit("Unexpected button font length")


def menu_table():
    # Extract just the stock helper_text entry from the user's QB archive.
    archive = (game / "data/pre/qb.prx").read_bytes()
    start = archive.index(b"scripts\\helper_text.qb\0")
    size, packed, name = struct.unpack_from("<III", archive, start - 12)
    if size != 4695 or not packed:
        raise SystemExit("Unexpected menu table")
    src = iter(archive[start + name:start + name + packed])
    out = bytearray()
    # LZSS with an initial window of spaces, write cursor at 4096 - 18.
    window = bytearray(b" " * 4096)
    while len(out) < size:
        flags = next(src)
        for bit in range(8):
            literal = flags & (1 << bit)
            if literal:
                count = 1
            else:
                lo, hi = next(src), next(src)
                ref = lo | ((hi & 240) << 4)
                count = 3 + (hi & 15)
            for i in range(count):
                value = next(src) if literal else window[(ref + i) & 4095]
                window[(len(out) - 18) & 4095] = value
                out.append(value)
            if len(out) >= size:
                break
    if len(out) != size or next(src, None) is not None:
        raise SystemExit("Unexpected menu table extent")
    return out


probe = r"""
#include "tools/switch_prompts.h"
#include "tools/hud.h"
#include <cstdio>
#include <cassert>
#include <array>
#include <string_view>
using namespace thps;
static_assert(Layout(1280, true, 640, 480, 0x144, true, false, false).Map(0, 640) == 160);
static_assert(Layout(1280, true, 640, 480, 0x144, true, false, false).Map(640, 640) == 1120);
static_assert(Layout(1920, true, 640, 480, 0x144, true, false, false).Map(320, 640) == 960);
static_assert(Layout(1920, true, 640, 480, 0x144, true, false, false).w == 1440);
static_assert(Layout(1280, false, 640, 480, 0x144, true, false, false).w == 1280);
static_assert(Layout(1280, true, 640, 480, 0x142, true, false, false).w == 1280);
static_assert(Layout(1280, true, 640, 480, 0x144, false, false, false).w == 1280);
static_assert(Layout(1280, true, 640, 480, 0x144, true, true, false).w == 1280);
static_assert(Layout(1280, true, 640, 480, 0x144, true, false, true).w == 1280);
static_assert(Layout(256, true, 256, 256, 0x144, true, false, false).w == 256);

int main(int, char** argv) {
    FILE* file = std::fopen(argv[1], "rb"); assert(file);
    std::array<uint8_t, 256*64> raw{};
    assert(std::fread(raw.data(),1,raw.size(),file) == raw.size());
    std::fclose(file);
    auto pix = raw;
    assert(!SwitchPrompts(pix.data(),pix.size()-1) && raw == pix);
    pix.back() ^= 1;
    auto other = pix;
    assert(!SwitchPrompts(pix.data(),pix.size()) && other == pix);
    pix = raw;
    assert(SwitchPrompts(pix.data(),pix.size()));
    std::array<bool,256*64> touched{};
    constexpr const char* names[] = {"X","Y","A","B","+","-","ZL","ZR","L","R"};
    static_assert(std::size(kPrompts) == std::size(names));
    int i=0;
    for (auto& k : kPrompts) {
        assert(k.label == std::string_view(names[i++]));
        unsigned paper=0, ink=0, change=0;
        for (int y=k.y; y<k.y+k.h; ++y)
            for (int x=k.x; x<k.x+k.w; ++x) {
                unsigned at=y*256+x;
                assert(at < pix.size() && !touched[at]);
                touched[at]=true;
                paper += pix[at]==61;
                ink += pix[at]==248;
                change += pix[at]!=raw[at];
            }
        assert(paper>20 && ink>10 && change>20);
    }
    for (size_t j=0; j<pix.size(); ++j) if (!touched[j]) assert(pix[j]==raw[j]);
    std::array<uint8_t,4695> menu{};
    file = std::fopen(argv[2], "rb"); assert(file);
    assert(std::fread(menu.data(),1,menu.size(),file) == menu.size());
    std::fclose(file);
    auto changed = menu;
    changed.back() ^= 1;
    auto otherMenu = changed;
    assert(!PromptText(changed.data(),changed.size()) && changed == otherMenu);
    assert(std::memcmp(menu.data()+1010, "\\m1 = Back", 11) == 0);
    assert(std::memcmp(menu.data()+1039, "\\m0 = Accept", 13) == 0);
    auto expected = menu;
    std::memcpy(expected.data()+1010, "(A) = Back", 11);
    std::memcpy(expected.data()+1039, "(B) = Accept", 13);
    assert(PromptText(menu.data(),menu.size()) && menu == expected);
    assert(!PromptText(menu.data(),menu.size()) && menu == expected);

    auto done = pix;
    assert(!SwitchPrompts(pix.data(),pix.size()) && pix == done);
    for (size_t n : {2833,3395,4695,14560,7404,25430,20194}) {
        std::array<uint8_t,25430> data{};
        assert(!PromptText(data.data(),n));
        for (auto b : data) assert(!b);
    }
}
"""
with tempfile.TemporaryDirectory(dir="build") as d:
    exe = Path(d) / "presentation.exe"
    buf = Path(d) / "font.bin"
    buf.write_bytes(font[104:104 + 256*64])
    subprocess.run(["g++", "-std=c++20", "-O2", "-x", "c++", "-", "-o", str(exe)],
                   input=probe.encode("ascii"), check=True)
    qb = Path(d) / "helper.bin"
    qb.write_bytes(menu_table())
    subprocess.run([exe, buf, qb], check=True, timeout=15)
print("PASS Career Options A Back / B Accept, Switch button glyphs, unchanged D-pad, negative inputs and HUD viewport")
