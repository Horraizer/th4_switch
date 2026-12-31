"""Compare complete texture snapshots before reusing a signature."""


def common(s, edit):
    tag = "// What a texture's signature"
    return edit(s, tag, """// Per backend, serialized by deko's gate. No guest/image pointers survive.
struct WholeChecks {
    static constexpr uint32_t cap = 4u << 20;
    struct Slot { uint64_t pos, sig; uint32_t size, retry; };
    Slot slots[4096]{};
    uint64_t end = 0, compared = 0, reused = 0;
    uint8_t bytes[cap];

    uint64_t Check(uint32_t data, const uint8_t* p, uint32_t n, uint64_t seed) {
        compared += n;
        Slot& m = slots[(data * 2654435769u) >> 20];
        // Active writers and eviction pressure use the original full hash.
        if (m.retry) {
            --m.retry;
            return Hash(p, n, seed);
        }
        if (m.size && (m.size != n || end - m.pos > cap ||
                       !thps::SnapshotEqual(bytes + (m.pos % cap), p, n))) {
            m.size = 0;
            m.retry = 7;
            return Hash(p, n, seed);
        }
        // The seed depends only on n. Address collisions are harmless.
        if (m.size) {
            reused += n;
            return m.sig;
        }
        uint32_t room = cap - uint32_t(end % cap);
        if (room < n) end += room;
        m.pos = end;
        m.size = n;
        end += (n + 63u) & ~63u;
        uint8_t* dst = bytes + (m.pos % cap);
        std::memcpy(dst, p, n);
        // Hash the captured bytes, never a second read of guest memory.
        return m.sig = Hash(dst, n, seed);
    }
};

uint64_t TextureSig(WholeChecks* cache, uint32_t data, uint32_t total) {
    if (!cache || total < 1024 || total > kSigWholeMax) return MemSig(data, total);
    const auto* p = static_cast<const uint8_t*>(kernel::HostPtr(data));
    const uint64_t seed = TextureHash(&total, sizeof(total), 1469598103934665603ull);
    return cache->Check(data, p, total, seed);
}

""" + tag)


def deko(s, edit):
    s = edit(s, '#include <optional>', '#include <optional>\n#include <memory>\n#include <new>')
    s = edit(s, 'bool ShowFps();', 'bool ShowFps(); bool TextureCompare();')
    s = edit(s, "    uint32_t check_frames_ = 1;", """    uint32_t check_frames_ = 1;
    std::unique_ptr<WholeChecks> texture_checks_;""")
    s = edit(s, "    check_frames_ = host::TextureCheckFrames();", """    check_frames_ = host::TextureCheckFrames();
    if (host::TextureCompare()) {
        texture_checks_.reset(new (std::nothrow) WholeChecks);
        if (!texture_checks_) LOGR("THPS4: texture snapshots unavailable, using full hashes");
    }""")
    s = edit(s, "return MemSig(d.data, total) ^ LockSig", "return TextureSig(texture_checks_.get(), d.data, total) ^ LockSig")
    return edit(s, "    stage_memo_hits_ = stage_memo_misses_ = 0;", """    stage_memo_hits_ = stage_memo_misses_ = 0;
    if (texture_checks_) {
        auto& w = *texture_checks_;
        LOGR("cpu: full signatures reused %.0f of %.0f eligible KB/frame",
             double(w.reused) / 1024 / n, double(w.compared) / 1024 / n);
        w.reused = w.compared = 0;
    }""")


def settings(s, edit):
    s = edit(s, 'bool g_core_layout = true;', 'bool g_core_layout = true;\nbool g_texture_compare = true;')
    s = edit(s, 'bool CoreLayout() {', 'bool TextureCompare() { return g_texture_compare; }\nbool CoreLayout() {')
    s = edit(s, '{"core_layout", g_core_layout},', '{"core_layout", g_core_layout},\n                  {"texture_compare", g_texture_compare},')
    return edit(s, '    g_core_layout = t["core_layout"]', '    g_texture_compare = t["texture_compare"].value_or(true);\n    g_core_layout = t["core_layout"]')
