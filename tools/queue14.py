"""Compute the unsigned range while filling a new immutable index entry."""

OLD = """            std::memcpy(store_->bytes + end_, src, size);
            // Limits belong to this exact immutable index snapshot.
            if (indices) {
                for (uint32_t i = 0; i < size; i += 2) {
                    uint16_t v;
                    std::memcpy(&v, store_->bytes + end_ + i, 2);
                    if (v < slot->lo) slot->lo = v;
                    if (v > slot->hi) slot->hi = v;
                }
            }"""
NEW = """            if (indices)
                FillIndices(store_->bytes + end_, static_cast<const uint8_t*>(src), size, *slot);
            else
                std::memcpy(store_->bytes + end_, src, size);"""

HELPER = """    // Capture admits even sizes from 6 through 65536. The same
    // unaligned loads feed the saved bytes and both unsigned bounds.
    [[gnu::noinline]] static void FillIndices(uint8_t* dst, const uint8_t* src, uint32_t size, Entry& slot) {
        uint16_t lo = 65535, hi = 0;
        uint32_t i = 0;
#if defined(__GNUC__)
        if (size >= 16) {
            using Words = uint16_t __attribute__((vector_size(16)));
            Words low;
            std::memcpy(&low, src, 16);
            std::memcpy(dst, &low, 16);
            Words high = low;
            for (i = 16; i + 16 <= size; i += 16) {
                Words v;
                std::memcpy(&v, src + i, 16);
                std::memcpy(dst + i, &v, 16);
                low = v < low ? v : low;
                high = v > high ? v : high;
            }
            for (unsigned j = 0; j < 8; ++j) {
                if (low[j] < lo) lo = low[j];
                if (high[j] > hi) hi = high[j];
            }
        }
#endif
        for (; i < size; i += 2) {
            uint16_t v;
            std::memcpy(&v, src + i, 2);
            std::memcpy(dst + i, &v, 2);
            if (v < lo) lo = v;
            if (v > hi) hi = v;
        }
        slot.lo = lo;
        slot.hi = hi;
    }

"""

def overlay(text, edit):
    anchor = "    void Reset() {"
    if text.count(OLD)!=1 or text.count(anchor)!=1 or "size < (indices ? 6u : 128u)" not in text:
        raise ValueError("Recheck GeometryStore capture bounds")
    import geometry20
    return geometry20.overlay(edit(edit(text, anchor, HELPER+anchor), OLD, NEW), edit)
