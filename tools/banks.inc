#ifndef __SWITCH__
    mutable uint64_t audit_saved_ = 0, audit_checked_ = 0;
#endif
    bool previous_device_ = false;
    // Dirty bits are indexed relative to State. VSC may start partway
    // through a block. Include both boundary blocks in every mask.
    static bool WrittenBank(size_t off, size_t n) {
        const size_t first = off / 64, last = (off + n - 1) / 64;
        const uint64_t lo = ~uint64_t(0) << (first & 63);
        const uint64_t hi = ~uint64_t(0) >> (63 - (last & 63));
        if (first / 64 == last / 64) return g_state_dirty[first / 64] & lo & hi;
        // At most 512 bytes per call can cross just one word boundary.
        return (g_state_dirty[first / 64] & lo) || (g_state_dirty[last / 64] & hi);
    }

    template<class F>
    bool VisitRanges(const State& s, F visit) const {
        const bool device = previous_device_ && &s == &d3d::State();
        for (const Range& r : ranges_) {
            const bool bank = device && (r.off == At(s, &s.simple) || r.off == At(s, &s.vsc));
            for (size_t off = r.off, end = r.off + r.len; off < end; off += 512) {
                const size_t len = std::min<size_t>(512, end - off);
                const bool skip = bank && !WrittenBank(off, len);
#ifndef __SWITCH__
                if (audit_state_ && bank) (skip ? audit_saved_ : audit_checked_) += len;
#endif
                if (skip) continue;
                if (!visit(off, len)) return false;
            }
        }
        return true;
    }
