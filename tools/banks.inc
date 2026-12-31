#ifndef __SWITCH__
    mutable uint64_t audit_saved_ = 0, audit_checked_ = 0;
#endif
    bool previous_device_ = false;

    // Dirty bits cover 64-byte blocks of State. Wire pieces start at a
    // field boundary instead. A misaligned field needs both neighbours.
    template<size_t Off, size_t Bytes, class F>
    bool VisitBank(F& visit) const {
        static_assert(Bytes && Bytes <= 4096 && Bytes % 64 == 0);
        constexpr size_t word = Off / 4096, shift = (Off / 64) % 64;
        constexpr size_t count = Bytes / 64;
        constexpr uint64_t mask = ~uint64_t(0) >> (64 - count);
        uint64_t bits = g_state_dirty[word] >> shift;
        if constexpr (shift + count + bool(Off % 64) > 64) {
            static_assert(shift > 0 && word + 1 < std::size(g_state_dirty));
            bits |= g_state_dirty[word + 1] << (64 - shift);
        }
        if constexpr (Off % 64) bits |= bits >> 1;
        bits &= mask;
#ifndef __SWITCH__
        if (audit_state_) {
            size_t checked = std::popcount(bits) * 64;
            audit_saved_ += Bytes - checked;
            audit_checked_ += checked;
        }
#endif
        for (; bits; bits &= bits - 1)
            if (!visit(Off + size_t(std::countr_zero(bits)) * 64, 64)) return false;
        return true;
    }

    template<size_t Off, size_t Bytes, class F>
    bool VisitGroup(F& visit) const {
        static_assert(Bytes && Bytes <= 512);
        constexpr size_t first = Off / 64, last = (Off + Bytes - 1) / 64;
        constexpr uint64_t lo = ~uint64_t(0) << (first % 64);
        constexpr uint64_t hi = ~uint64_t(0) >> (63 - last % 64);
        bool touched;
        if constexpr (first / 64 == last / 64)
            touched = g_state_dirty[first / 64] & lo & hi;
        else
            touched = (g_state_dirty[first / 64] & lo) || (g_state_dirty[last / 64] & hi);
#ifndef __SWITCH__
        if (audit_state_) (touched ? audit_checked_ : audit_saved_) += Bytes;
#endif
        return !touched || visit(Off, Bytes);
    }

    template<class F>
    bool VisitRanges(const State& s, F visit) const {
        if (!previous_device_ || &s != &d3d::State()) {
            for (const Range& r : ranges_)
                for (size_t i = 0; i < r.len; i += 512)
                    if (!visit(r.off + i, std::min<size_t>(512, r.len - i))) return false;
            return true;
        }
        // Same fields and order as StateRanges, with compile-time masks.
        // Guest code can change deferred states and the index/FVF group
        // directly, so both are still read even on a clean device.
        static_assert(std::is_standard_layout_v<State>);
        constexpr size_t rs = offsetof(State, rs), vsc = offsetof(State, vsc);
        constexpr size_t psc = offsetof(State, psc), mat = offsetof(State, material);
        constexpr size_t ix = offsetof(State, index_buffer), sc = offsetof(State, scissor_count);
        constexpr size_t tr = offsetof(State, transforms), row = sizeof(s.transforms[0]);
        static_assert(offsetof(State, simple) == 0 && rs == 8192);
        static_assert(offsetof(State, textures) - rs > 1024);
        return VisitBank<0, 4096>(visit) && VisitBank<4096, 4096>(visit) &&
               visit(rs, 512) && visit(rs + 512, 512) &&
               visit(rs + 1024, offsetof(State, textures) - rs - 1024) &&
               visit(ix, offsetof(State, vs) - ix) &&
               VisitBank<vsc, psc - vsc>(visit) &&
               VisitGroup<psc, 512>(visit) &&
               VisitGroup<psc + 512, offsetof(State, rt) - psc - 512>(visit) &&
               VisitGroup<sc, tr - sc>(visit) &&
               VisitGroup<tr + 2 * row, 2 * row>(visit) &&
               VisitGroup<tr + 16 * row, 4 * row>(visit) &&
               VisitGroup<tr + 256 * row, row>(visit) &&
               VisitGroup<mat, 512>(visit) &&
               VisitGroup<mat + 512, sizeof(State) - mat - 512>(visit);
    }
