"""Reuse the per-thread FVF and decode raw formats once per draw."""


def vertex(s, edit):
    s = edit(s, "HostElement HostFormat(uint32_t type) {\n    if (g_packed_strides.load(std::memory_order_relaxed))",
             "HostElement HostFormat(uint32_t type, bool packed) {\n    if (packed)")
    s = edit(s, "    int nregs;\n};", "    int nregs;\n    HostElement formats[16]{};\n};")
    s = edit(s, "bool RawReadable(const State& s, const Inputs& inputs) {",
             "bool RawReadable(const State& s, Inputs& inputs) {\n"
             "    const bool packed = g_packed_strides.load(std::memory_order_relaxed);")
    s = edit(s, "HostElement he = HostFormat(in.type);\n        uint32_t stride",
             "const HostElement he = inputs.formats[k] = HostFormat(in.type, packed);\n        uint32_t stride")
    s = edit(s, "if (g_packed_strides.load(std::memory_order_relaxed) && he.format",
             "if (packed && he.format")
    return edit(s, "HostElement he = HostFormat(in.type);", "const HostElement he = inputs.formats[k];")


def runtime(path, source, edit):
    if path == "gpu/vertex.h":
        anchor = "void FvfInputs(uint32_t fvf, VertexShader& out);"
        return edit(source, anchor, anchor + "\nuint32_t StreamZeroStride(const State& s);")
    if path == "xdk/d3d8.cpp":
        a = source.index("uint32_t VertexBytes() {")
        b = source.index("\n}", a)
        return source[:a] + "uint32_t VertexBytes() {\n    return gpu::StreamZeroStride(g_state);" + source[b:]
    if path != "gpu/vertex.cpp":
        return source
    source = vertex(source, edit)
    a = source.index("// the declaration's register layout")
    b = source.index("// D3DFVF:", a)
    source = source[:a] + """// Per-thread scratch. Consume before another layout lookup.
const VertexShader* PickLayout(const State& s) {
    if (s.vs_handle & 1) return s.vs.get();
    struct Slot { uint32_t key = 1; VertexShader layout; };
    static thread_local Slot slot;
    if (slot.key != s.vs_handle) {
        FvfInputs(s.vs_handle, slot.layout);
        slot.key = s.vs_handle;
    }
    return &slot.layout;
}

""" + source[b:]
    old = "    VertexShader fvf_layout;\n    const VertexShader* layout = PickLayout(s, fvf_layout);"
    if source.count(old) != 2:
        raise ValueError("Unexpected vertex layout callers")
    source = edit(source, old, "    const VertexShader* layout = PickLayout(s);")
    source = edit(source, "void FvfInputs(", """uint32_t StreamZeroStride(const State& s) {
    const auto* v = PickLayout(s);
    return v ? v->stream_stride[0] : 0;
}

void FvfInputs(""")
    return edit(source, "    // per stream: its stride", """    if (!(s.vs_handle & 1)) {
        // FvfInputs appends tightly packed elements to stream zero only.
        const auto& st = s.streams[0];
        const uint32_t end = layout->stream_stride[0];
        if (!st.vb || !end) return false;
        const uint32_t stride = st.stride ? st.stride : end;
        auto& sp = out[0];
        sp.base = mem::VirtualFromPhysical(kernel::R32(st.vb + kResData));
        sp.from = sp.base + first_vertex * stride;
        sp.bytes = (span - 1) * stride + std::max(stride, end);
        return true;
    }
    // per stream: its stride""")
