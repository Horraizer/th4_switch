"""Remove the layout-only State and the device-reset stack temporary."""

OLD = """    static const State s;
    return {
        {At(s, &s.simple), At(s, &s.rs) - At(s, &s.simple)},
        {At(s, &s.rs), At(s, &s.textures) - At(s, &s.rs)},
        {At(s, &s.index_buffer), At(s, &s.vs) - At(s, &s.index_buffer)},
        {At(s, &s.vsc), At(s, &s.psc) - At(s, &s.vsc)},
        {At(s, &s.psc), At(s, &s.rt) - At(s, &s.psc)},
        {At(s, &s.scissor_count), At(s, &s.transforms) - At(s, &s.scissor_count)},
        {At(s, &s.transforms[2]), 2 * sizeof(s.transforms[0])},
        {At(s, &s.transforms[16]), 4 * sizeof(s.transforms[0])},
        {At(s, &s.transforms[256]), sizeof(s.transforms[0])},
        {At(s, &s.material), sizeof(State) - At(s, &s.material)},
    };"""
NEW = """    static_assert(std::is_standard_layout_v<State>);
    constexpr size_t tr = offsetof(State, transforms), row = sizeof(State::transforms[0]);
    constexpr auto span = [](size_t a, size_t b) { return Range{a, b - a}; };
    constexpr Range layout[] = {
        span(offsetof(State, simple), offsetof(State, rs)),
        span(offsetof(State, rs), offsetof(State, textures)),
        span(offsetof(State, index_buffer), offsetof(State, vs)),
        span(offsetof(State, vsc), offsetof(State, psc)),
        span(offsetof(State, psc), offsetof(State, rt)),
        span(offsetof(State, scissor_count), tr),
        {tr + 2 * row, 2 * row},
        {tr + 16 * row, 4 * row},
        {tr + 256 * row, row},
        span(offsetof(State, material), sizeof(State)),
    };
    // The piece builder consumes these ranges in ascending block order.
    static_assert([](const auto& ranges) {
        size_t end = 0;
        for (auto r : ranges) {
            if (r.off < end || r.off >= sizeof(State) || !r.len || r.len > sizeof(State) - r.off) return false;
            end = r.off + r.len;
        }
        return true;
    }(layout));
    return {layout, layout + std::size(layout)};"""
BUILD = """        piece_at_.assign(bits + 1, 0);
        for (size_t b = 0; b < bits; b++) {
            for (const Range& r : ranges_) {
                size_t lo = std::max(b * 64, r.off), hi = std::min(b * 64 + 64, r.off + r.len);
                if (lo < hi) pieces_.push_back({lo, hi - lo});
            }
            piece_at_[b + 1] = uint32_t(pieces_.size());
        }"""
ORDERED = """        size_t count = 0;
        for (const Range& r : ranges_) count += (r.off + r.len - 1) / 64 - r.off / 64 + 1;
        pieces_.reserve(count);
        piece_at_.assign(bits + 1, 0);
        for (const Range& r : ranges_) {
            const size_t end = r.off + r.len;
            for (size_t lo = r.off; lo < end;) {
                const size_t b = lo / 64, hi = std::min(end, (b + 1) * 64);
                pieces_.push_back({lo, hi - lo});
                ++piece_at_[b + 1];
                lo = hi;
            }
        }
        for (size_t b = 0; b < bits; ++b) piece_at_[b + 1] += piece_at_[b];"""
RESET = """    g_state = gpu::State{};
    gpu::TouchAllState();"""
IN_PLACE = """    // Under the device lock, replace the complete State in its own
    // storage. Keep the original shader release order and all defaults.
    static_assert(std::is_nothrow_default_constructible_v<gpu::State>);
    g_state.vs.reset();
    g_state.ps.reset();
    std::destroy_at(&g_state);
    std::construct_at(&g_state);
    gpu::TouchAllState();"""
CHANGES = {
    "gpu/render_thread.cpp": ((OLD, NEW), (BUILD, ORDERED)),
    "xdk/d3d8.cpp": ((RESET, IN_PLACE),),
}


def runtime(path, text, edit):
    changes = CHANGES.get(path, ())
    if all(text.count(b) == 1 and a not in text for a, b in changes):
        return text
    for a, b in changes:
        if text.count(a) != 1 or b in text:
            raise ValueError("Recheck state setup in " + path)
        text = edit(text, a, b)
    return text
