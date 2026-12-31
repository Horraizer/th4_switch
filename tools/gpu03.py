"""Limit immutable pipeline invalidation to the inputs used by BindState."""


def deko(source, edit):
    member = "    thps::DrawBindings<Assembled> bindings_;"
    call = "bindings_.Reuse(pgen, sh.vs, sh.ps, a)"
    if source.count(member) != 1 or source.count(call) != 1:
        raise ValueError("Unexpected deko draw cache")
    source = edit(source, member, member + """
    // The global generation changes on texture, constant and viewport edits.
    // Keep it for those paths. Only fold equivalent generations for BindState.
    // BeginRender resets bindings_ on attachment changes. Reuse still checks
    // both shaders, topology, vertex elements and strides on every draw.
    struct PipelineGeneration {
        uint64_t seen = 0, key = 0;
        using Words = std::array<uint32_t, 24>;
        Words last{};

        uint64_t Get(const State& s, uint64_t gen, bool valid) {
            if (!gen) { seen = 0; return 0; }
            if (seen == gen) return key;
            uint32_t scale;
            std::memcpy(&scale, &s.zscale, sizeof(scale));
            auto m = [&](uint32_t method) { return s.simple[method >> 2]; };
            const Words now{
                m(kMBlendEnable), m(kMSrcBlend), m(kMDestBlend), m(kMBlendColor),
                m(kMBlendOp), m(kMZFunc), m(kMColorWriteEnable), m(kMZWriteEnable),
                m(kMStencilWriteMask), m(kMStencilFunc), m(kMStencilRef), m(kMStencilMask),
                m(kMStencilZFail), m(kMStencilPass), m(kMSolidOffsetEnable), m(kMSlopeScale),
                m(kMDepthOffset), m(kMDepthClipControl), s.rs[kRsCullMode], s.rs[kRsFillMode],
                s.rs[kRsZEnable], s.rs[kRsStencilEnable], s.rs[kRsStencilFail], scale};
            if (!seen || !valid || now != last) {
                last = now;
                key = gen;
            }
            seen = gen;
            return key;
        }
    } pipeline_;""")
    return edit(source, call, "bindings_.Reuse(pipeline_.Get(s, pgen, dynamic_.valid), sh.vs, sh.ps, a)")
