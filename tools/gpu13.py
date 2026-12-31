"""Compare draw constants in the existing CPU-cached uniform upload."""


def deko(text, edit):
    text = edit(text, """    // the complete active range and owns its own copy across command slots.""",
                """    // the complete active range. Reuse never crosses a command slot.""")
    text = edit(text, """    if (gpu::g_reuse_constants.load(std::memory_order_relaxed) && last.gen == upload_gen_ && last.bytes == bytes &&
        !state_gen && last.data.size() == bytes && !std::memcmp(last.data.data(), data, bytes)) {
        const_reused_++;
        return last.at;
    }""", """    // The current slot is append-only, including across partial submits.
    // The GPU only reads this range. BeginWork advances upload_gen_ before
    // any draw can reuse a slot. Never read back an uncached allocation.
    const bool direct = &last == &last_dc_ && !state_gen && bytes <= kUboRange &&
                        core_.config().upload_cached;
    if (gpu::g_reuse_constants.load(std::memory_order_relaxed) && last.gen == upload_gen_ && last.bytes == bytes &&
        !state_gen && !last.state_gen) {
        const uint8_t* previous = direct && last.at ? last.at.cpu :
                                  last.data.size() == bytes ? last.data.data() : nullptr;
        if (previous && !std::memcmp(previous, data, bytes)) {
            const_reused_++;
            return last.at;
        }
    }""")
    return edit(text, "    if (state_gen) last.data.clear();",
                "    if (state_gen || (direct && u)) last.data.clear();")
