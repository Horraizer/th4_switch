"""Narrow dirty register visits and reuse the submission lock for free batches."""

def runtime(path, source, edit):
    if path != "gpu/render_thread.cpp":
        return source

    def patch(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError("Unexpected queue anchor: " + old)
        source = edit(source, old, new)

    anchor = "            for (size_t off = r.off, end = r.off + r.len; off < end; off += 512) {"
    patch(anchor, """            // Use sparse visits for the two large, explicitly marked banks.
            // Dirty bits are State-relative, wire pieces are range-relative.
            if (bank && (r.off == At(s, &s.simple) || r.off == At(s, &s.vsc)) && !(r.len & 63)) {
                for (size_t off = r.off; off < r.off + r.len; off += 2048) {
                    const size_t n = std::min<size_t>(32, (r.off + r.len - off) / 64);
                    const size_t word = off / 4096, shift = (off / 64) & 63;
                    uint64_t bits = g_state_dirty[word] >> shift;
                    // Up to 33 source blocks for 32 pieces at a nonzero byte phase.
                    if (shift + n + bool(off & 63) > 64)
                        bits |= g_state_dirty[word + 1] << (64 - shift);
                    if (off & 63) bits |= bits >> 1;
                    const uint64_t mask = (uint64_t(1) << n) - 1;
                    bits &= mask;
#ifndef __SWITCH__
                    if (audit_state_) {
                        const size_t touched = std::popcount(bits);
                        audit_saved_ += (n - touched) * 64;
                        audit_checked_ += touched * 64;
                    }
#endif
                    if (bits == mask) {
                        for (size_t j = 0; j < n; j += 8)
                            if (!visit(off + j * 64, std::min<size_t>(8, n - j) * 64)) return false;
                        continue;
                    }
                    for (; bits; bits &= bits - 1)
                        if (!visit(off + size_t(std::countr_zero(bits)) * 64, 64)) return false;
                }
                continue;
            }
""" + anchor)

    patch("""            if (free_.empty()) {
                b = new Batch;
            } else {
                b = free_.back();
                free_.pop_back();
            }
        }
""", """            b = TakeFreeLocked();
        }
        return StartBatch(b ? b : new Batch);
    }

    Batch* TakeFreeLocked() {
        if (free_.empty()) return nullptr;
        Batch* b = free_.back();
        free_.pop_back();
        return b;
    }

    Batch* StartBatch(Batch* b) {
""")
    patch("""        uint64_t id = cur_->id;
        {
            std::lock_guard lock(m_);
            queue_.push_back(cur_);
        }
        cv_.notify_one();
        cur_ = NewBatch();""", """        uint64_t id = cur_->id;
        Batch* next;
        {
            std::lock_guard lock(m_);
            queue_.push_back(cur_);
            next = TakeFreeLocked();
        }
        cv_.notify_one();
        // On an empty pool allow a newly recycled batch before allocating.
        cur_ = next ? StartBatch(next) : NewBatch();""")
    return source
