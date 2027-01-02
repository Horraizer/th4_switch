"""Share the frame and address checks of a 4928 stream bind."""
from hashlib import sha256
from textwrap import indent

PATH = "xdk/d3d8.cpp"
OPEN = "#if defined(THPS_REFERENCE_BIND26) || !HAS_D3D_InternalAddRef || !HAS_D3D_InternalRelease\n"
END = "#endif  // THPS_REFERENCE_BIND26\n\n"
FIRST = "// Only at 0x378BA."
STOP = "HLE_STDCALL(D3DDevice_DrawVertices,"
PAIR = "77257f48c7e779eaaf3a6f5e1f114e881132926596131422e3fd5c92f92f2bd0"
REFS = "0b572d5771c377a2fc6e4be122ef9933b309ef14b433de0cbc6f880d57c15069"

RELOAD = """    // Reload after Release, including if the guest changed EBP or the mesh.
    const uint32_t first = ctx.ebp + 10u;
    if ((first & 0x03ffffffu) <= 0x04000000u - 42u) [[likely]] {
        const auto* p = static_cast<const uint8_t*>(HostPtr(first));
        uint16_t count;
        std::memcpy(&ctx.eax, p + 38, 4);
        std::memcpy(&count, p, 2);
        ctx.ecx = count;
        std::memcpy(&ctx.edx, p + 34, 4);
    } else {
@reload@    }
"""

FAST = """// Both reference calls use the same stack frame under the same lock.
// Bit 30 excludes the D stack and F0 mirror. Bit 27 excludes the 08
// mirror. Neither four-byte resource word can overlap the D frame.
// The two words CAN overlap one another and the stream table.
static inline bool Bind26(X86Context& ctx, uint32_t n, uint32_t vb,
                          uint32_t stride, uint32_t old) {
    static_assert(HAS_D3D_InternalAddRef && HAS_D3D_InternalRelease);
    const uint32_t bottom = ctx.esp - 12;
    if ((bottom >> 28) != 13 || (bottom & 0x03ffffffu) > 0x03fffff4u ||
        !vb || !old || ((vb | old) & 0x48000000u)) return false;

    auto* const ram = ::kernel::g_base;
    uint32_t common;
    std::memcpy(&common, ram + vb, 4);
    if ((common & 0x70000u) == 0x50000u) return false;
    const uint32_t add[] = {0xfffffff0u, vb};
    std::memcpy(ram + bottom + 4, add, 8);
    ctx.last_icall = SYM(D3D_InternalAddRef);
    common += 0x80000u;
    std::memcpy(ram + vb, &common, 4);
    W32(kStreams + n * kStreamSize + XDK_Stream_Stride, stride);
    W32(kStreams + n * kStreamSize + XDK_Stream_Buffer, vb);

    // Only now is it safe to read old. A parent/free can still call
    // into guest code. Do not repeat the bind on that path.
    std::memcpy(&common, ram + old, 4);
    if ((common & 0x70000u) == 0x50000u || (common & 0x78ffffu) == 0x80000u) [[unlikely]] {
        GUEST_CALL(D3D_InternalRelease, ctx, {old});
    } else {
        const uint32_t drop[] = {ctx.esi, 0xfffffff0u, old};
        std::memcpy(ram + bottom, drop, 12);
        ctx.last_icall = SYM(D3D_InternalRelease);
        common -= 0x80000u;
        std::memcpy(ram + old, &common, 4);
    }
    return true;
}

"""


def runtime(path, text, edit, reverse=False):
    if path != PATH:
        return text
    if text.count(FIRST) != 1 or text.count(STOP) != 1:
        raise ValueError("Ambiguous stream pair")
    start = text.index(FIRST)
    end = text.index(STOP, start)
    refs = text[text.index("// Fast device references"):text.index("void Walk(uint32_t end);")]
    before = text[start:end].split("#else\n", 1)[0]
    if sha256(before.encode()).hexdigest() != PAIR or sha256(refs.encode()).hexdigest() != REFS:
        raise ValueError("Check stream pair and device references")
    body = before[before.index("static_assert("):]
    ops = body[body.index("        AddRef("):body.index("        g_state.streams")]
    body = body.replace(ops, "        if (!Bind26(ctx, n, vb, stride, old)) [[unlikely]] {\n" +
                        indent(ops, "    ") + "        }\n")
    loads = body[body.index("    ctx.eax ="):body.index("    thps::stack::Push<4>(ctx, base, 0x378D5")]
    body = body.replace(loads, RELOAD.replace("@reload@", indent(loads, "    ")))
    patched = OPEN + before + "#else\n" + FAST + body + END
    if "THPS_REFERENCE_BIND26" in text or "Bind26" in text:
        if text.count(patched) != 1 or text.count("THPS_REFERENCE_BIND26") != 2 or text.count("Bind26") != 2:
            raise ValueError("Unexpected bind override")
        return edit(text, patched, before) if reverse else text
    return text if reverse else edit(text, before, patched)
