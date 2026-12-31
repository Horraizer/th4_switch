"""Cache the deko3d descriptor itself. Never alias a failed allocation to linear_."""


def deko(text, edit):
    text = edit(text, "samplers kept for good", "the first two sampler slots stay pinned")
    text = edit(text, "    std::unordered_map<uint64_t, uint32_t> samplers_;", """
    using SamplerKey = std::array<uint32_t, 8>;
    struct SamplerHash {
        size_t operator()(const SamplerKey& key) const {
            return Hash(key.data(), sizeof(key));
        }
    };
    std::unordered_map<SamplerKey, uint32_t, SamplerHash> samplers_;
    uint32_t sampler_rolls_ = 0;
    void ReserveDrawSamplers();""")
    text = edit(text, "    DkSampler sc;", """    // Two presentation samplers and at most four independent stages.
    if (core_.config().sampler_descriptors < 6) return false;
    DkSampler sc{};""")
    text = edit(text, "    DkSampler sd;", "    DkSampler sd{};")
    text = edit(text, "Sampler slots live for the backend lifetime.",
                "ReserveDrawSamplers clears the memo before slot reuse.")
    i = text.index("uint32_t DekoBackend::SamplerSlot(")
    j = text.index("\n}", i) + 2
    text = edit(text, text[i:j], """uint32_t DekoBackend::SamplerSlot(const DkSampler& s) {
    // Raw DkSampler includes ABI padding. Distinct float inputs may also
    // produce the same hardware state. Compare all 32 encoded bytes.
    DkSamplerDescriptor d{};
    dkSamplerDescriptorInitialize(&d, &s);
    SamplerKey key;
    static_assert(sizeof(key) == sizeof(d));
    std::memcpy(key.data(), &d, sizeof(d));
    auto [it, inserted] = samplers_.try_emplace(key, next_sampler_);
    if (!inserted) return it->second;
    const uint32_t slot = next_sampler_++;
    if (!core_.WorkOpen()) BeginWork();
    dynamic_.Reset();
    dkCmdBufPushData(Cb(), core_.SamplerDescriptors() + DkGpuAddr(slot) * sizeof(d), &d, sizeof(d));
    desc_dirty_ = true;
    return slot;
}

void DekoBackend::ReserveDrawSamplers() {
    if (next_sampler_ + 4 <= core_.config().sampler_descriptors) return;
    // Only roll between draws, before the first handle is assembled. Older
    // reads finish before the in-order descriptor writes. Barrier() below
    // invalidates the descriptor cache before this draw uses those writes.
    if (!core_.WorkOpen()) BeginWork();
    Hazard(true);
    for (auto it = samplers_.begin(); it != samplers_.end();) {
        if (it->second >= 2) it = samplers_.erase(it);
        else ++it;
    }
    for (auto& stage : sampler_memo_)
        for (auto& mode : stage)
            for (auto& m : mode) m.valid = false;
    next_sampler_ = 2;
    ++sampler_rolls_;
}""")
    text = edit(text, "    std::array<DkResHandle, 4> tex;\n    for (int i = 0; i < 4; i++) tex[i] =",
                "    ReserveDrawSamplers();\n    std::array<DkResHandle, 4> tex;\n    for (int i = 0; i < 4; i++) tex[i] =")
    return edit(text, "    const auto samples = render_sampler_.Take();",
                """    LOGR("perf: sampler slots %u of %u, lifetime rolls %u",
         next_sampler_, core_.config().sampler_descriptors, sampler_rolls_);
    const auto samples = render_sampler_.Take();""")
