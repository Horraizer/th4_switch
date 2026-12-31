"""Reuse fixed-function vertex selection and unchanged sampler state."""


def deko(source, edit):
    gen = "    const uint64_t pgen = gpu::g_vsc_generation_valid ? gpu::g_state_generation : 0;"
    source = edit(source, gen + "\n", "")
    source = edit(source, "    struct PixelMemo {", """    struct VertexMemo {
        uint64_t gen = 0, decode = 0;
        uint32_t fvf = 0;
        uint16_t regs = 0;
        bool pre = false, points = false;
        DrawShaders sh{};
    } vertex_memo_;
    struct PixelMemo {""")
    source = edit(source, """    DrawShaders sh = ClassifyShaders<DrawShaders>(s, a);
    if (sh.prog) EnsureProgramHash(s);
    sh.vkey = VertexKey(s, a, sh);
    EnsureVertexShader(s, a, sh);""", gen + """
    // Only shader selection. Stream addresses, uploads and bindings stay live.
    auto& vm = vertex_memo_;
    const bool fvf = pgen && !(s.vs_handle & 1);
    const bool points = a.topology == Topology::Points;
    const bool match = fvf && vm.sh.vs && vm.fvf == s.vs_handle && vm.decode == a.decode &&
                       vm.regs == a.regs && vm.pre == a.pretransformed && vm.points == points;
    DrawShaders sh;
    if (match && vm.gen == pgen) {
        sh = vm.sh;
    } else {
        sh = ClassifyShaders<DrawShaders>(s, a);
        if (match && !std::memcmp(&vm.sh.fk, &sh.fk, sizeof(sh.fk))) {
            vm.gen = pgen;
            sh = vm.sh;
        } else {
            if (sh.prog) EnsureProgramHash(s);
            sh.vkey = VertexKey(s, a, sh);
            EnsureVertexShader(s, a, sh);
            if (fvf) vm = {pgen, a.decode, s.vs_handle, a.regs, a.pretransformed, points, sh};
        }
    }""")
    source = edit(source, "    struct SamplerMemo {", "    struct SamplerMemo {\n        uint64_t gen = 0;")
    fn = "StageSampler(const State& s, int i, const DrawTextures& stages, bool clamp)"
    if source.count(fn) != 2:
        raise ValueError("StageSampler signature")
    source = edit(source, fn, fn[:-1] + ", uint64_t gen)")
    source = edit(source, "StageSampler(s, i, stages, clamp)", "StageSampler(s, i, stages, clamp, pgen)")
    return edit(source, """        m.shadow == shadow && m.tss == tss)
        return m.slot;
    m.valid = true;""", """        m.shadow == shadow && ((gen && m.gen == gen) || m.tss == tss)) {
        m.gen = gen;
        return m.slot;
    }
    m.gen = gen;
    m.valid = true;""")
