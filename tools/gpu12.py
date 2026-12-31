"""Separate vertex declarations and matching shader binds from raster state."""


def deko(text, edit):
    anchor = "    thps::DrawBindings<Assembled> bindings_;"
    text = edit(text, anchor, anchor + """
    // Track the full declaration, independent of shader and raster changes.
    // A normal bindings_ hit already guarantees identical layout and shaders.
    thps::DrawBindings<Assembled> inputs_;""")
    anchor = "    void BindState(const State& s, const Assembled& a, const DrawShaders& sh);"
    text = edit(text, anchor, anchor + """
    DkVtxAttribState input_attrs_[16]{};
    uint32_t input_count_ = 0;""")
    text = edit(text, "    struct Dynamic {", """    struct Dynamic {
        const void *vs = nullptr, *ps = nullptr;
        bool layout_match = false, keep_inputs = false;""")
    text = edit(text, "        void Reset() { valid = false; }",
                "        void Reset() { valid = keep_inputs = layout_match = false; }")
    text = edit(text, """    if (!reuse) {
        const DkShader* pair[] = {sh.vs, sh.ps};
        dkCmdBufBindShaders(cmd, DkStageFlag_GraphicsMask, pair, 2);
    }
    const bool same = reuse && dynamic_.valid;""", """    if (!reuse) {
        // Only CPU attribute words survive a pass change. Always emit on a
        // cold pass, a shader change, a new layout or untracked generation.
        dynamic_.layout_match = inputs_.Reuse(pgen ? 1 : 0, nullptr, nullptr, a);
        dynamic_.keep_inputs = dynamic_.valid && dynamic_.layout_match &&
                               dynamic_.vs == sh.vs && dynamic_.ps == sh.ps;
        if (!dynamic_.keep_inputs) {
            const DkShader* pair[] = {sh.vs, sh.ps};
            dkCmdBufBindShaders(cmd, DkStageFlag_GraphicsMask, pair, 2);
            dynamic_.vs = sh.vs;
            dynamic_.ps = sh.ps;
        }
    }
    const bool same = reuse ? dynamic_.valid : dynamic_.keep_inputs;""")
    a = text.index("    DkVtxAttribState attribs[16];", text.index("void DekoBackend::BindState("))
    b = text.index("    dkCmdBufBindVtxAttribState(cmd, attribs, na);", a)
    c = text.index("    DkRasterizerState rs;", b)
    loop = text[text.index("    for (uint32_t r", a):b]
    emit = text[b:c]

    def indent(block):
        return "".join("    " + line for line in block.splitlines(True) if line.strip())

    return edit(text, text[a:c], """    auto& attribs = input_attrs_;
    auto& na = input_count_;
    if (!dynamic_.layout_match) {
        na = 0;
""" + indent(loop) + """    }
    if (!dynamic_.keep_inputs) {
""" + indent(emit) + """    }

""")
