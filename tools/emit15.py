"""Reuse the full 4928 point kernel for XYZ output with a separate W."""
from hashlib import sha256
from pathlib import Path
import re

NAME = "__imp__sub_001269A6"
START = "X86_FUNC(" + NAME + ")"
STOP = "X86_WEAK_FUNC(sub_001269A6,"
PIN = "f757ac9ac955f32a1e6527603d0e3e50b049bc98d1a6c24ce9935b871c134e7a"
POINT = "2f7bb4082592abf53cf537a34749c73c2e2d5892247c2d733c2268099d86e751"
TAG = "THPS_REFERENCE_EMIT15"
HEAD = "#ifndef " + TAG + "\n"
TAIL = "#endif  // " + TAG + "\n"
BLOCK = re.compile(HEAD + ".*?" + TAIL, re.S)


def original(text):
    return BLOCK.sub("", text)


def body(text):
    if text.count(START) != 1 or text.count(STOP) != 1:
        raise ValueError("Unexpected projection entry")
    start = text.index(START)
    return text[start:text.index(STOP, start)]


def overlay(text, edit):
    raw = original(text)
    old = body(raw)
    point = Path(__file__).with_name("point04.inc").read_text("ascii")
    if TAG in raw or sha256(old.encode("ascii")).hexdigest() != PIN or (
            sha256(point.encode("ascii")).hexdigest() != POINT):
        raise ValueError("Changed projection or point kernel")
    # At this site the caller's saved words and argument loads already
    # happened. Reuse all eight x87 slots, including the popped values.
    kernel = point[point.index("    float point[3];"):point.index("    std::memcpy(base + thps_va(dst)")]
    kernel = edit(kernel, "__imp__sub_0012628D(ctx, base);\n        return;", "return false;")
    fast = """    {
    const uint32_t src = ctx.eax, mat = ctx.edx, dst = ctx.ecx;
    if ((src & 0x03ffffffu) <= 0x03fffff4u &&
        (mat & 0x03ffffffu) <= 0x03ffffc0u &&
        (dst & 0x03ffffffu) <= 0x03fffff4u) {
    auto project15 = [&]<bool PC24>() {
""" + kernel + """    // Finish all input reads before XYZ. Store W last even on overlap.
    std::memcpy(base + thps_va(dst), out, 12);
    X86_MEMF32(ctx.ebp - 4u) = out[3];
    return true;
    };
    if ((ctx.fcw & 0x300) ? project15.operator()<false>() : project15.operator()<true>())
        goto projected15;
    }
    }
"""
    first, resume = "\t// 001269B3 ", "\t// 00126A2B "
    new = edit(old, first, HEAD + fast + TAIL + first)
    new = edit(new, resume, HEAD + "projected15:\n" + TAIL + resume)
    previous = edit(raw, old, new)
    # The stance projection loop calls this three times per triangle.
    # XYZ and W have separate destinations. Do not merge the stores,
    # lose their overlap order or bypass the precision-24 fallback.
    pair = """#if defined(__GNUC__) && !defined(THPS_REFERENCE_SPHERE20)
    if (ctx.fcw & 0x300) {
        float xyzw20[4];
        const bool ok20 = [&] {
#include "sphere20.inc"
        }();
        if (ok20) {
            std::memcpy(base + thps_va(dst), xyzw20, 12);
            X86_MEMF32(ctx.ebp - 4u) = xyzw20[3];
            goto projected15;
        }
    } else
#endif
"""
    mark = "    if ((ctx.fcw & 0x300) ? project15"
    new = edit(new, mark, pair + mark)
    out = edit(raw, old, new)
    if text not in (raw, previous, out):
        raise ValueError("Modified projection overlay")
    return out
