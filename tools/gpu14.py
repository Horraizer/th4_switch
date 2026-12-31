"""Bound fixed-transform DC copies by the highest shader-visible field."""


def deko(text, edit):
    text = edit(text, "    struct DcKey {", """    struct DcKey {
        // The built-in pixel generators never use the fixed transform tail.
        // FixedVertexHlsl reads through wvn, then only statically indexed
        // texture transforms and, when lit, material and active lights.
        static size_t FixedEnd(const FixedKey& f) {
            if (gpu::g_shader_hooks) return sizeof(DrawConstants);
            if (f.light & 1u) {
                for (unsigned i = 8; i; --i)
                    if ((f.types >> (2 * (i - 1))) & 3u)
                        return offsetof(DrawConstants, lt) + i * sizeof(DrawConstants::lt[0]);
                return offsetof(DrawConstants, lt);
            }
            for (unsigned i = 4; i; --i)
                if (f.tex[i - 1] & 0x700u)
                    return offsetof(DrawConstants, tm) + i * sizeof(DrawConstants::tm[0]);
            return offsetof(DrawConstants, tm);
        }
        size_t end = sizeof(DrawConstants);""")
    text = edit(text, "    const DcKey dkey{gpu::g_vsc_generation_valid",
                """    const DcKey dkey{sh.fixed_transform ? DcKey::FixedEnd(sh.fk) : sizeof(DrawConstants),
                     gpu::g_vsc_generation_valid""")
    return edit(text, "dc = ConstantsReused(last_dc_, &c, cbytes);",
                "dc = ConstantsReused(last_dc_, &c, std::min(cbytes, dkey.end));")
