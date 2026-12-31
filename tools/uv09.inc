// Only immutable, already bound XYZ/diffuse/UV buffers can reuse a scan.
// Transforms and generated coordinates are checked before each lookup.
struct StaticUV {
    struct Entry {
        uint64_t generation;
        uint32_t offset;
        uint16_t count;
        bool unit;
    };
    Entry slots[2048]{};

    bool Unit(const State& s, const Assembled& a) {
        const auto& b = a.buffers[0];
        const auto& uv = a.elements[9];
        const auto& view = thps::replay_geometry;
        const uintptr_t at = uintptr_t(b.src) - uintptr_t(view.data);
        if (s.vs_handle != 0x142 || a.regs != 0x209 || a.buffer_count != 1 ||
            a.elements[0].format != DXGI_FORMAT_R32G32B32_FLOAT ||
            a.elements[3].format != DXGI_FORMAT_B8G8R8A8_UNORM ||
            uv.format != DXGI_FORMAT_R32G32_FLOAT || uv.buffer || uv.offset != 16 ||
            b.stride != 24 || a.vertex_count < 8 || a.vertex_count > 4096 ||
            !a.vertices.empty() || !view.generation || !view.data || !b.src ||
            at >= view.size || b.bytes > view.size - at || b.bytes < 24 * a.vertex_count)
            return UnitTexcoords(s, a);
        for (const auto& t : s.tss)
            if ((t[kTssTextureTransformFlags] & 0xFF) || (t[kTssTexCoordIndex] & 0xFFFF0000))
                return false;
        auto& e = slots[(uint32_t(at) * 2654435761u) >> 21];
        if (e.generation != view.generation || e.offset != at || e.count != a.vertex_count)
            e = {view.generation, uint32_t(at), uint16_t(a.vertex_count), UnitTexcoords(s, a)};
        return e.unit;
    }
};
