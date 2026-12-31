#pragma once
#include <atomic>
#include <cstdint>

#include "core/input.h"

namespace thps {

// The pad lock serializes writers. The render thread only needs the mode,
// independent of the startup preference stored in the settings file.
class FpsToggle {
public:
    void Filter(int port, input::Pad& pad) {
        if (port != 0 || !pad.connected) return;
        constexpr uint16_t clicks = (1u << 6) | (1u << 7);  // Xbox L3 and R3
        const auto held = pad.buttons & clicks;
        if (!held) {
            latched_ = false;
            return;
        }
        if (!latched_) {
            if (held != clicks) return;  // individual clicks belong to the game
            latched_ = true;
            step_.store((step_.load(std::memory_order_relaxed) + 1) % 3, std::memory_order_relaxed);
        }
        // Consume both clicks, including the release tail of the shortcut.
        pad.buttons &= ~clicks;
    }

    enum Mode { Hidden, Rate, Timing };

    Mode Display(bool initial) const {
        const unsigned step = step_.load(std::memory_order_relaxed);
        if (step == 2) return Timing;
        return (initial != (step == 1)) ? Rate : Hidden;
    }

    bool Visible(bool initial) const { return Display(initial) != Hidden; }

private:
    bool latched_ = false;
    std::atomic<unsigned> step_{0};
};

inline FpsToggle fps_toggle;

// Written and read only on the render thread. Keep a rolling history even
// when hidden so the second chord can immediately explain a recent hitch.
struct FrameHistory {
    static constexpr unsigned count = 60;
    uint64_t ns[count]{};
    unsigned head = 0;

    void Push(uint64_t gap) {
        ns[head] = gap;
        if (++head == count) head = 0;
    }
    uint64_t At(unsigned i) const { return ns[(head + i) % count]; }
    uint64_t Latest() const { return At(count - 1); }
    uint64_t Peak() const {
        uint64_t peak = 0;
        for (auto v : ns) if (v > peak) peak = v;
        return peak;
    }
};
inline FrameHistory frame_history;

}  // namespace thps
