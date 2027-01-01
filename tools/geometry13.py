"""Specialize the primary-view point transform at the 4928 sphere entry."""
from hashlib import sha256
from pathlib import Path

START = "X86_FUNC(__imp__sub_0003C290)"
STOP = "X86_WEAK_FUNC(sub_0003C290,"
TAG = "THPS_REFERENCE_GEOMETRY13"
HEAD = "#ifndef " + TAG + "\n"
TAIL = "#endif  // " + TAG + "\n"
PIN = "df4af99a76bdd35582b5967012870795e78d3d5384b3f9cca9d81c26b9c72319"
POINT = "2f7bb4082592abf53cf537a34749c73c2e2d5892247c2d733c2268099d86e751"


def original(text):
    if TAG not in text:
        return text
    if text.count(HEAD) != 2 or text.count(TAIL) != 2:
        raise ValueError("Broken geometry13 markers")
    for _ in range(2):
        a, rest = text.split(HEAD, 1)
        _, b = rest.split(TAIL, 1)
        text = a + b
    return text


def body(text):
    if text.count(START) != 1 or text.count(STOP) != 1:
        raise ValueError("Unexpected sphere entry")
    i = text.index(START)
    return text[i:text.index(STOP, i)]


def overlay(text, edit):
    raw = original(text)
    old = body(raw)
    point = Path(__file__).with_name("point04.inc").read_text("ascii")
    for src, pin in ((old, PIN), (point, POINT)):
        if sha256(src.encode("ascii")).hexdigest() != pin:
            raise ValueError("Changed sphere or point implementation")
    # Reuse the actual transform, including x87 slots and finite checks.
    math = point[point.index("    float point[3];"):point.index("    std::memcpy(&ctx.eax")]
    math = edit(math, "__imp__sub_0012628D(ctx, base);\n        return;",
                "sub_0012628D(ctx, base);\n        goto projected13;")
    math = edit(math, "base + thps_va(dst)", "frame + 28")
    # Frame [sp-16,sp+36) fits one 64 MiB bank. Stores must precede
    # all point/matrix reads, even when src or mat aliases a pushed word.
    fast = """    if ((ctx.fcw & 0x300) && ((ctx.esp - 16u) & 0x03ffffffu) <= 0x03ffffccu &&
        (ctx.ecx & 0x03ffffffu) <= 0x03fffff4u) {
    const uint32_t src = ctx.ecx;
    constexpr bool PC24 = false;
    constexpr uint32_t mat = 0x25bae8u;
    const uint32_t dst = ctx.esp + 12u;
    ctx.esp -= 16u;
    auto* frame = base + thps_va(ctx.esp);
    const uint32_t words[] = {0x3c2e9u, dst, src, mat};
    std::memcpy(frame, words, 16);
    ctx.edx = dst;
""" + math + """    ctx.eax = dst;
    ctx.esp += 16;
    goto projected13;
    }
"""
    entry = "\t// 0003C2D9 "
    resume = '#include "sphere07.inc"\n'
    new = edit(old, entry, HEAD + fast + TAIL + entry)
    new = edit(new, resume, HEAD + "projected13:\n" + TAIL + resume)
    previous = edit(raw, old, new)
    pair = """#if defined(__GNUC__) && !defined(THPS_REFERENCE_SPHERE20)
    float xyzw20[4];
    const bool ok20 = [&] {
#include "sphere20.inc"
    }();
    if (!ok20) [[unlikely]] {
        sub_0012628D(ctx, base);
        goto projected13;
    }
    std::memcpy(frame + 28, xyzw20, sizeof(xyzw20));
    ctx.ecx = dst;
    ctx.edx = mat;
#else
"""
    new = edit(new, math, pair + math + "#endif\n")
    import scene23
    before23 = edit(raw, old, new)
    result = edit(raw, old, scene23.overlay(new, edit))
    if text not in (raw, previous, before23, result) and text != edit(
            raw, old, scene23.overlay(new, edit, legacy=True)):
        raise ValueError("Modified geometry13 overlay")
    return result
