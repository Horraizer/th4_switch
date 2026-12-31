"""Use one checked address translation for adjacent Xbox draw arguments."""

WORDS = """// The 4928 draw entries take three consecutive stack arguments. Always
// read under the device lock and after pending commands have been walked.
template<class Args>
static inline std::array<uint32_t, 3> DrawWords13(const Args& a) {
    if constexpr (std::is_same_v<Args, ::kernel::Args>) {
        const uint32_t start = a.ctx.esp + 4u;
        if ((start & 0x03ffffffu) <= 0x03fffff4u) [[likely]] {
            std::array<uint32_t, 3> v;
            std::memcpy(v.data(), HostPtr(start), 12);
            return v;
        }
    }
    return {a[0], a[1], a[2]};
}

"""
DIRECT = """    if (g_backend) g_backend->Draw(g_state, a[0], a[1], a[2], nullptr);"""
INDEXED = """    const uint8_t* indices = a[2] ? static_cast<const uint8_t*>(HostPtr(a[2])) : nullptr;
    if (g_backend) g_backend->Draw(g_state, a[0], 0, a[1], indices);"""
CHANGES = (
    ("HLE_STDCALL(D3DDevice_SetStreamSource, 3) {",
     WORDS + "HLE_STDCALL(D3DDevice_SetStreamSource, 3) {"),
    ("    uint32_t n = a[0] & 15, vb = a[1], stride = a[2];",
     "    const auto words = DrawWords13(a);\n    uint32_t n = words[0] & 15, vb = words[1], stride = words[2];"),
    ("    uint32_t reg = a[0], src = a[1], n = a[2];\n    // Four float4",
     "    const auto [reg, src, n] = DrawWords13(a);\n    // Four float4"),
    (DIRECT, """    if (g_backend) {
        const auto [prim, start, count] = DrawWords13(a);
        g_backend->Draw(g_state, prim, start, count, nullptr);
    }"""),
    (INDEXED, """    if (g_backend) {
        const auto [prim, count, address] = DrawWords13(a);
        const uint8_t* indices = address ? static_cast<const uint8_t*>(HostPtr(address)) : nullptr;
        g_backend->Draw(g_state, prim, 0, count, indices);
    }"""),
)


def runtime(path, text, edit):
    if path != "xdk/d3d8.cpp":
        return text
    for old, new in CHANGES:
        if text.count(old) != 1:
            raise ValueError("Recheck the 4928 draw entry")
        text = edit(text, old, new)
    return text
