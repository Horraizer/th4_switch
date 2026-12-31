"""Skip redundant deko3d commands only within a run of compatible game draws."""


def deko(source, edit):
    def patch(old, new):
        nonlocal source
        source = edit(source, old, new)

    source = '#include "gpu/hud.h"\n' + source
    anchor = "    thps::DrawBindings<Assembled> bindings_;"
    patch(anchor, anchor + """
    struct Dynamic {
        bool valid = false;
        DkGpuAddr vc{}, dc{};
        std::array<DkResHandle, 4> tex{};
        float x{}, w{}, h{};
        std::array<int32_t, 4> clip{};
        void Reset() { valid = false; }
    } dynamic_;""")

    # Keep existing pipeline invalidations and their adjacent commands intact.
    for anchor in ("    bindings_.Reset();", "    core_.EndWork();", "    core_.SubmitPartial();",
                   "    bind_gen_++;", "    sh.ok = core_.LoadShader",
                   "    dkCmdBufPushData(Cb(), core_.Image", "        dkCmdBufPushData(Cb(), core_.Sampler"):
        pad = " " * (len(anchor) - len(anchor.lstrip()))
        patch(anchor, pad + "dynamic_.Reset();\n" + anchor)
    for anchor in ("void DekoBackend::Hazard(bool full) {",
                   "void DekoBackend::BeforeCopy(Image* src, Image* dst) {",
                   "uint32_t src_rects, uint32_t dst_points) {\n    DK_GATE();"):
        patch(anchor, anchor + "\n    dynamic_.Reset();")

    patch("    DkResHandle tex[4];", "    std::array<DkResHandle, 4> tex;")
    patch("""    for (DkStage st : {DkStage_Vertex, DkStage_Fragment}) {
        dkCmdBufBindUniformBuffer(cmd, st, 0, vc.gpu, kUboRange);
        dkCmdBufBindUniformBuffer(cmd, st, 1, dc.gpu, kUboRange);
    }
    dkCmdBufBindTextures(cmd, DkStage_Fragment, 0, tex, 4);""",
          """    const bool same = reuse && dynamic_.valid;
    const bool set_vc = !same || dynamic_.vc != vc.gpu;
    const bool set_dc = !same || dynamic_.dc != dc.gpu;
    if (set_vc || set_dc) {
        for (DkStage st : {DkStage_Vertex, DkStage_Fragment}) {
            if (set_vc) dkCmdBufBindUniformBuffer(cmd, st, 0, vc.gpu, kUboRange);
            if (set_dc) dkCmdBufBindUniformBuffer(cmd, st, 1, dc.gpu, kUboRange);
        }
        dynamic_.vc = vc.gpu;
        dynamic_.dc = dc.gpu;
    }
    if (!same || dynamic_.tex != tex) {
        dkCmdBufBindTextures(cmd, DkStage_Fragment, 0, tex.data(), 4);
        dynamic_.tex = tex;
    }""")
    patch("    SetViewport(0, 0, W, H);", """    const auto canvas = thps::Layout(W, s.vs_handle == 0x144 && app::Widescreen(),
        size.w, size.h, s.vs_handle, s.textures[0] != 0, stages.info[0].rect, stages.rt[0]);
    if (!same || dynamic_.w != canvas.w || dynamic_.x != canvas.x || dynamic_.h != H) {
        SetViewport(canvas.x, 0, canvas.w, H);
        dynamic_.x = canvas.x;
        dynamic_.w = canvas.w;
        dynamic_.h = H;
    }""")
    patch("    float sx = W / size.w, sy = H / size.h;", """    float sy = H / size.h;
    const auto clip_x = [&](float x) { return PixelBoundary(canvas.Map(x, size.w), 1.f); };""")
    for field in ("s.viewport.x", "s.viewport.x + s.viewport.w", "s.scissors[0]", "s.scissors[2]"):
        patch(f"PixelBoundary(float({field}), sx)", f"clip_x(float({field}))")
    patch("""    SetScissor(std::clamp(x0, 0, int32_t(W)), std::clamp(y0, 0, int32_t(H)), std::clamp(x1, 0, int32_t(W)),
               std::clamp(y1, 0, int32_t(H)));""",
          """    const std::array<int32_t, 4> clip{
        std::clamp(x0, 0, int32_t(W)), std::clamp(y0, 0, int32_t(H)),
        std::clamp(x1, 0, int32_t(W)), std::clamp(y1, 0, int32_t(H))};
    if (!same || dynamic_.clip != clip) {
        SetScissor(clip[0], clip[1], clip[2], clip[3]);
        dynamic_.clip = clip;
    }
    dynamic_.valid = true;""")
    return source
