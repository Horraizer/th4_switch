#pragma once
#include <cstddef>
#include <cstdint>
#include <cstring>

namespace thps {

// Exact equality only. Static geometry and texture snapshots tend to be
// identical for thousands of bytes. Accumulate independent 16-byte XORs
// without finding or ordering the first differing byte as memcmp must.
// Both pointers may be unaligned. Never load beyond the recorded extent.
inline bool SnapshotEqual(const void* lhs, const void* rhs, size_t n) {
    const auto* a = static_cast<const uint8_t*>(lhs);
    const auto* b = static_cast<const uint8_t*>(rhs);
#if defined(__GNUC__) && !defined(THPS_REFERENCE_COMPARE13)
    using Block = uint64_t __attribute__((vector_size(16)));
    if (n >= 128) {
        const auto diff = [&](size_t offset) {
            Block x, y;
            std::memcpy(&x, a + offset, sizeof(x));
            std::memcpy(&y, b + offset, sizeof(y));
            return x ^ y;
        };
        do {
            const Block x = (diff(0) | diff(16)) | (diff(32) | diff(48));
            const Block y = (diff(64) | diff(80)) | (diff(96) | diff(112));
            const Block z = x | y;
            if (z[0] | z[1]) return false;
            n -= 128;
            a += 128;
            b += 128;
        } while (n >= 128);
    }
#endif
    return !n || !std::memcmp(a, b, n);
}

}  // namespace thps
