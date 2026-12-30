#pragma once
#include <atomic>
#include <cstdint>

#include "core/input.h"

namespace thps {

// The pad lock serializes writers. The render thread only needs the bit,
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
            inverted_.store(!inverted_.load(std::memory_order_relaxed), std::memory_order_relaxed);
        }
        // Consume both clicks, including the release tail of the shortcut.
        pad.buttons &= ~clicks;
    }

    bool Visible(bool initial) const {
        return initial != inverted_.load(std::memory_order_relaxed);
    }

private:
    bool latched_ = false;
    std::atomic<bool> inverted_{false};
};

inline FpsToggle fps_toggle;

}  // namespace thps
