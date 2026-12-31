"""Reduce stream scans and use the fixed layout of 0x142 triangle strips."""


def runtime(path, source, edit):
    def patch(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError(old)
        source = edit(source, old, new)

    if path == "gpu/vertex.cpp":
        anchor = "    int regs[16];\n    int nregs = CollectRegs"
        patch(anchor, """    // XYZ, diffuse, UV. Keep general assembly for other strides,
    // converted reference draws, and layouts without a bound stream.
    if (kRawVertices && g_native_polygons.load(std::memory_order_relaxed) &&
        prim == 6 && s.vs_handle == 0x142 && s.streams[0].stride == 24 &&
        (s.streams[0].vb || (t_copies && (*t_copies)[0].data))) {
        out.regs = (1u << 0) | (1u << 3) | (1u << 9);
        out.elements[0] = {DXGI_FORMAT_R32G32B32_FLOAT, 0, 0};
        out.elements[3] = {DXGI_FORMAT_B8G8R8A8_UNORM, 0, 12};
        out.elements[9] = {DXGI_FORMAT_R32G32_FLOAT, 0, 16};
        const bool dense = uint64_t(d.span) <= uint64_t(d.count) * kDenseSpanPerVertex + kDenseSpanSlack;
        AddRawBuffer(s, *layout, layout->inputs[0], d, dense, out);
        out.vertex_count = dense ? d.span : d.count;
        g_perf_asm_raw.fetch_add(1, std::memory_order_relaxed);
        return DrawNative(d, dense, out);
    }

""" + anchor)

    if path != "gpu/render_thread.cpp":
        return source
    patch("        for (size_t i = 0; i < 16; i++) {\n            const StreamSpan& sp",
          """        const size_t streams = (s.vs_handle & 1) ? 16 : 1;
        for (size_t i = 0; i < streams; i++) {
            const StreamSpan& sp""")
    return source
