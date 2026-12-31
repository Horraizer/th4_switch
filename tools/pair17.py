"""Join a fixed bind/draw pair and submit complete inline lists directly."""
from hashlib import sha256
from textwrap import indent

CALLS = "e680724855d294f95f88fd43eb83060003825b6f97fbb5ece3b11cdaeb5d6689"
BIND = "4cc84d405dec7a759cb444dc5dfcbb0f6267e8ec912a30950223abd21477ffe4"
DRAW = "16e09995822ea7d2698924c312ea4968073d778f8fee2a3b5f396b01413e8c54"
ENTRY = "X86_FUNC(__imp__sub_000378BA)"
DECL = "X86_FUNC(THPSStreamDraw17);\n"
OPEN = "#ifdef THPS_REFERENCE_PAIR17\n"
CLOSE = """#else
    THPSStreamDraw17(ctx, base);
#endif  // THPS_REFERENCE_PAIR17
"""


def check(text, pin):
    if sha256(text.encode("ascii")).hexdigest() != pin:
        raise ValueError("Recheck the 4928 stream/draw pair")


def overlay(text):
    prior = text
    if OPEN in text:
        text = text.replace(DECL, "").replace(OPEN, "").replace(CLOSE, "")
    if "THPS_REFERENCE_PAIR17" in text or "THPSStreamDraw17" in text:
        raise ValueError("Unexpected stream/draw override")
    start = text.index(ENTRY)
    i = text.index("#ifdef THPS_REFERENCE_STACK", start)
    j = text.index("\t// 000378D5", i)
    check(text[i:j], CALLS)
    out = text[:start] + DECL + text[start:i] + OPEN + text[i:j] + CLOSE + text[j:]
    if prior not in (out, text):
        raise ValueError("Unexpected stream/draw override")
    return out


def body(text, name, pin):
    head = "HLE_STDCALL(D3DDevice_" + name + ", 3) {"
    if text.count(head) != 1:
        raise ValueError(name)
    entry = text[text.index(head):].split("\n}", 1)[0]
    check(entry, pin)
    # Reuse the exact operations between the lock and the final return.
    return indent("\n".join(entry.splitlines()[2:-1]), "    ")


FUSED = """// Only at 0x378BA. Keep both stack frames, reference changes and the
// argument reload after Walk. No guest call separates these two SDK calls.
static_assert(SYM(D3DDevice_SetStreamSource) == 0x117b90);
static_assert(SYM(D3DDevice_DrawIndexedVertices) == 0x1141b0);
static_assert(!hle::Find("D3DDevice_SetStreamSource").mapped);
static_assert(!hle::Find("D3DDevice_DrawIndexedVertices").mapped);
X86_FUNC(THPSStreamDraw17) {
    thps::stack::Push<4>(ctx, base, 0x378C3u, 0, ctx.esi, ctx.edx);
    std::lock_guard<std::recursive_mutex> lock(g_lock);
    {
        const ::kernel::Args a{ctx};
@bind@
    }
    ::kernel::Return(ctx, 0, 3);
    ctx.eax = R32(ctx.ebp + 0x30u);
    ctx.ecx = R16(ctx.ebp + 0x0Au);
    ctx.edx = R32(ctx.ebp + 0x2Cu);
    thps::stack::Push<4>(ctx, base, 0x378D5u, ctx.edx, ctx.ecx, ctx.eax);
    {
        const ::kernel::Args a{ctx};
@draw@
    }
    ::kernel::Return(ctx, 0, 3);
}

"""

OLD = """    const bool ribbon = prim == 5 && !(count % 3) && g_state.vs_handle == 0x42 && stride == 16;
    const bool quads = prim == 8 && !(count & 3) &&
        ((g_state.vs_handle == 0x144 && stride == 28) ||
         (g_state.vs_handle == 0x142 && stride == 24) ||
         (g_state.vs_handle == 0x042 && stride == 16));
    if ((quads || ribbon) && count <= 4096) {"""
LISTS = """    // A full triangle (including textured trails) or quad list may be
    // copied straight to the queue. Strips, fans and partial lists cannot.
    const bool complete = (prim == 5 && !(count % 3)) || (prim == 8 && !(count & 3));
    const bool fixed = (g_state.vs_handle == 0x144 && stride == 28) ||
                       (g_state.vs_handle == 0x142 && stride == 24) ||
                       (g_state.vs_handle == 0x042 && stride == 16);
    if (complete && fixed && count <= 4096) {"""
UP = """HLE_STDCALL(D3DDevice_DrawVerticesUP, 4) {
    std::lock_guard<std::recursive_mutex> lock(g_lock);
    Walk(Dev(kDevPush));"""
AUDIT = r"""#ifndef __SWITCH__
        if (queued && prim == 5 && stride != 16 && std::getenv("THPS_VERIFY_QUADS"))
            std::fprintf(stderr, "inline17: stride=%u bytes=%u\n", stride, count * stride);
#endif
        if (queued) return;"""


def runtime(path, text, edit):
    if path != "xdk/d3d8.cpp":
        return text
    code = FUSED.replace("@bind@", body(text, "SetStreamSource", BIND))
    code = code.replace("@draw@", body(text, "DrawIndexedVertices", DRAW))
    entry = "HLE_STDCALL(D3DDevice_DrawVertices, 3)"
    for old, new in (
        ('#include "xdk/hle.h"', '#include "xdk/hle.h"\n#include "stack10.h"'),
        (entry, code + entry),
        (OLD, LISTS),
        ("        if (queued) return;", AUDIT),
        (UP, UP.replace("Walk(Dev(kDevPush));",
                        "if (uint32_t end = Dev(kDevPush); end != g_walk) Walk(end);")),
    ):
        if text.count(old) != 1:
            raise ValueError("Recheck the D3D8 list and stream paths")
        text = edit(text, old, new)
    return text
