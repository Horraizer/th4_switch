"""Skip cold device fields in both SendState and the UP quad merge test."""


def runtime(path, source, edit):
    def patch(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError("Unexpected producer anchor: " + old)
        source = edit(source, old, new)

    if path == "xdk/d3d8.cpp":
        # Serialize each update and its dirty bits with SendState/CleanState.
        for name, nargs in (("SetTransform", 2), ("SetMaterial", 1), ("SetScreenSpaceOffset", 2)):
            hook = f"HLE_STDCALL(D3DDevice_{name}, {nargs}) {{"
            patch(hook, hook + "\n    std::lock_guard<std::recursive_mutex> lock(g_lock);")

        def mark(anchor, *fields):
            indent = anchor[:len(anchor) - len(anchor.lstrip())]
            patch(anchor, "".join(indent + f"gpu::TouchState(g_state, &g_state.{f}, sizeof(g_state.{f}));\n"
                                  for f in fields) + anchor)

        mark("    std::memcpy(g_state.transforms[pc]", "transforms[pc]")
        mark("    std::memcpy(g_state.material", "material")
        mark("        std::memcpy(g_state.lights[i]", "lights[i]")
        mark("        g_state.light_enable =", "light_enable")
        mark("    g_state.ss_offset_x =", "ss_offset_x", "ss_offset_y")
        mark("    g_state.zscale =", "zscale")
        mark("    for (uint32_t i = 0; i < n && reg + i < 16;", "psc")
        mark("    g_state.scissor_count = 0;", "scissor_count")
        mark("    g_state.scissor_count = std::min", "scissor_count", "scissors")
        # Both target changes and SetViewport call this helper. Device reset
        # also calls TouchAllState, covering vattr (no separate 4928 setter).
        mark("    auto& v = g_state.viewport;", "viewport")
        if "g_state.vattr" in source or source.count("g_state.viewport =") != 3:
            raise ValueError("Recheck 4928 viewport and attribute writers")

    if path == "gpu/render_thread.cpp":
        patch("            const bool bank = device && (r.off == At(s, &s.simple) || r.off == At(s, &s.vsc));",
              """            // Only ranges listed in StateRanges participate. Keep deferred
            // RS/TSS and the index/FVF group unconditional. The device's
            // remaining plain ranges have explicit writer notifications.
            const bool bank = device && (r.off == At(s, &s.simple) || r.off >= At(s, &s.vsc));""")
        patch("            // straight to the written blocks, each cut to the ranges it overlaps",
              """            previous_device_ = false;
            // straight to the written blocks, each cut to the ranges it overlaps""")
    return source
