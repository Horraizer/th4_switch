#pragma once
#include <cstdint>

namespace thps {
// Use the high bits so repeated groups of 2, 4, 8 ... draws do not keep
// selecting the same member. Only the owning thread touches these.
struct DrawSampler {
    uint32_t serial = 0;
    uint64_t count = 0;
    bool Next(bool all = false) {
        ++serial;
        if (!all && (serial * 2654435769u >> 25)) return false;
        ++count;
        return true;
    }
    uint64_t Take() {
        const auto n = count;
        count = 0;
        return n;
    }
};
struct TitleWindow {
    uint64_t total = 0, peak = 0, state = 0, geometry = 0;
    unsigned frames = 0, late = 0;
    uint64_t draws = 0, capture = 0, late_draws = 0, late_capture = 0, late_total = 0;
    void Frame(uint64_t ns, uint64_t calls, uint64_t capture_ns) {
        draws += calls;
        capture += capture_ns;
        ++frames;
        total += ns;
        if (ns > peak) peak = ns;
        if (ns > 16666666u) {
            ++late;
            late_draws += calls;
            late_capture += capture_ns;
            late_total += ns;
        }
    }
    void Sample(uint64_t state_ns, uint64_t through_copy_ns) {
        state += state_ns;
        if (through_copy_ns >= state_ns) geometry += through_copy_ns - state_ns;
    }
};
}  // namespace thps
