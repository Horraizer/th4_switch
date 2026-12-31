"""Avoid empty command walks and redundant combiner and constant updates."""
import re


def runtime(path, text, edit):
    if path == "gpu/texture.cpp":
        # SetPixelShader or an inline command can overwrite a mapped
        # constant even if its source is unchanged. Check the live value.
        start = text.index("void ApplyPixelConstants(")
        patch = text[start:]
        use = "    auto mine = "
        patch = edit(patch, use, """    auto store = [&](uint32_t i, uint32_t value) {
        if (s.simple[i] != value) {
            TouchSimple(s, i);
            s.simple[i] = value;
        }
    };
""" + use)
        patch, n = re.subn(r"TouchSimple\(s, (.+?)\), s\.simple\[\1\] = (PackColor\(s\.psc\[\w+\]\));",
                           r"store(\1, \2);", patch)
        if n != 4:
            raise ValueError("Unexpected pixel constant mapping")
        return text[:start] + patch
    if path != "xdk/d3d8.cpp":
        return text

    # A shader definition restores 48 consecutive words in five ranges.
    # Each range fits a single dirty block. Sparse state uses WriteSimple.
    start = text.index("    for (int i = 0; i < 8; i++) {", text.index("// the definition loads the combiner"))
    stop = text.index("    put(gpu::kMPsFinalAbcd", start)
    if text[start:stop].count("put(") != 6:
        raise ValueError("Unexpected combiner fields")
    text = edit(text, text[start:stop], """    static_assert(gpu::kMPsConstant1 + 32 == gpu::kMPsAlphaOutputs);
    auto group = [&]<uint32_t method, size_t words>(const uint32_t* src) {
        constexpr size_t bytes = words * sizeof(*src);
        static_assert(offsetof(gpu::State, simple) == 0 && method % 64 + bytes <= 64);
        auto* dst = &g_state.simple[method >> 2];
        if (std::memcmp(dst, src, bytes)) {
            gpu::TouchSimple(g_state, method >> 2);
            std::memcpy(dst, src, bytes);
        }
    };
    group.operator()<gpu::kMPsAlphaInputs, 8>(d);
    group.operator()<gpu::kMPsConstant0, 8>(d + 10);
    group.operator()<gpu::kMPsConstant1, 16>(d + 18);
    group.operator()<gpu::kMPsRgbInputs, 8>(d + 34);
    group.operator()<gpu::kMPsRgbOutputs, 8>(d + 45);
""")

    start = text.index("    gpu::TouchState(g_state, &g_state.psc")
    stop = text.index("    gpu::ApplyPixelConstants(", start)
    slow = "".join("    " + line for line in text[start:stop].splitlines(keepends=True))
    text = edit(text, text[start:stop], """    // Four float4 registers are the common update. Guest aliases can
    // break contiguity across a 64 MiB bank, so retain individual loads.
    constexpr size_t bytes = 4 * sizeof(g_state.psc[0]);
    if (!reg && n == 4 && (src & 0x03ffffffu) <= 0x04000000u - bytes) {
        const void* words = HostPtr(src);
        if (std::memcmp(g_state.psc.data(), words, bytes)) {
            gpu::TouchState(g_state, g_state.psc.data(), bytes);
            std::memcpy(g_state.psc.data(), words, bytes);
        }
    } else {
""" + slow + """    }
""")
    start = text.index("HLE_STDCALL(D3DDevice_DrawVertices,")
    stop = text.index("// DrawVerticesUP(", start)
    draws = text[start:stop]
    if draws.count("Walk(Dev(kDevPush));") != 2:
        raise ValueError("Unexpected deferred draw entry")
    # Reading the cursor still happens under the device lock. Walk on
    # every unequal value, including a rewind or a pending query packet.
    draws = edit(draws, "Walk(Dev(kDevPush));",
                 "if (uint32_t end = Dev(kDevPush); end != g_walk) Walk(end);")
    return text[:start] + draws + text[stop:]
