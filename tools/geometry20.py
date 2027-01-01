"""Exact byte checks for reused geometry only, after the queue14 fill overlay."""

import capture22

OLD = "    void Reset() {"
TEST = "!SnapshotEqual(store_->bytes + slot->at, src, size)"
FAST = TEST.replace("SnapshotEqual", "GeometryEqual20")
HELPER = """    // Only Capture calls this, after validating 6 <= n <= 65536.
    // Retain SnapshotEqual's early exit per full 128-byte block. Check
    // the short suffix inline. Overlapping endpoint loads stay inside
    // the original span, including tails shorter than one vector.
    static inline bool GeometryEqual20(const uint8_t* a, const void* src, uint32_t n) {
#if defined(__GNUC__) && !defined(THPS_REFERENCE_COMPARE13)
        const auto* b = static_cast<const uint8_t*>(src);
        using V = uint64_t __attribute__((vector_size(16)));
        auto diff = [&](uint32_t i) {
            V x, y;
            std::memcpy(&x, a+i, 16);
            std::memcpy(&y, b+i, 16);
            return x ^ y;
        };
        if (n < 16) {
            auto scalar = [&]<class T>(T x) {
                T y, u, v;
                std::memcpy(&x, a, sizeof(T));
                std::memcpy(&y, b, sizeof(T));
                std::memcpy(&u, a+n-sizeof(T), sizeof(T));
                std::memcpy(&v, b+n-sizeof(T), sizeof(T));
                return !((x ^ y) | (u ^ v));
            };
            return n < 8 ? scalar(uint32_t{}) : scalar(uint64_t{});
        }
        const uint32_t bulk = n & ~127u;
        if (bulk && !SnapshotEqual(a, b, bulk)) return false;
        const uint32_t tail = n - bulk;
        if (!tail) return true;
        V x = diff(n-16);
        if (tail > 16) x |= diff(bulk);
        if (tail > 32) x |= diff(bulk+16) | diff(n-32);
        if (tail > 64) x |= diff(bulk+32) | diff(bulk+48) | diff(n-48) | diff(n-64);
        return !(x[0] | x[1]);
#else
        return SnapshotEqual(a, src, n);
#endif
    }

"""


HELPER = capture22.bulk(HELPER)


def overlay(text, edit):
    text = capture22.lookup(text, edit)
    original = text.replace(HELPER + OLD, OLD).replace(FAST, TEST)
    guard = "size < (indices ? 6u : 128u) || size > 65536"
    if (original.count(guard) != 1 or original.count(OLD) != 1 or
            original.count(TEST) != 1 or "GeometryEqual20" in original):
        raise ValueError("Recheck geometry capture")
    result = edit(edit(original, OLD, HELPER + OLD), TEST, FAST)
    if text not in (original, result):
        raise ValueError("Partial geometry capture overlay")
    return result
