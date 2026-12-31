"""Omit b0 only for built-in draws that cannot read vertex program registers."""


def deko(text, edit):
    text = edit(text, "    struct Dynamic {", """    struct Dynamic {
        // An aligned uniform allocation can never have this address.
        static constexpr DkGpuAddr NoVc = ~DkGpuAddr{0};""")
    text = edit(text, """    Upload vc = ConstantsReused(last_vsc_, s.vsc.data(), sizeof(s.vsc),
                                gpu::g_vsc_generation_valid ? gpu::g_vsc_generation : 0);""", """    // Only VertexProgramHlsl reads c[]. The built-in fixed vertex and
    // pixel paths read b1. Hooks can add arbitrary access to b0. Leave
    // last_vsc_ untouched so a later program checks the current generation.
    Upload vc{Dynamic::NoVc, nullptr};
    if (sh.prog || gpu::g_shader_hooks)
        vc = ConstantsReused(last_vsc_, s.vsc.data(), sizeof(s.vsc),
                             gpu::g_vsc_generation_valid ? gpu::g_vsc_generation : 0);""")
    return edit(text, "    const bool set_vc = !same || dynamic_.vc != vc.gpu;",
                "    const bool set_vc = vc.gpu != Dynamic::NoVc && (!same || dynamic_.vc != vc.gpu);")
