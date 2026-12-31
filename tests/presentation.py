"""Verify sprite coordinates, the real Xbox font, and the 16:9 HUD viewport."""
from pathlib import Path
import os
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
game = next(Path("work/input").glob("*/default.xbe")).parent
font = (game / "data/fonts/ButtonsXbox.fnt.xbx").read_bytes()
if len(font) != 17660:
    raise SystemExit("Unexpected button font length")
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
    auto done = pix;
    assert(!SwitchPrompts(pix.data(),pix.size()) && pix == done);
    for (size_t n : {2833,3395,14560,7404,25430,20194}) {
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
    subprocess.run([exe, buf], check=True, timeout=15)
print("PASS Switch button glyphs, unchanged D-pad, negative inputs and HUD viewport")
