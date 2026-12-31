#pragma once
#include <cstdint>

namespace thps {
// The Xbox widescreen camera already increases horizontal world coverage.
// Its sprite layer still positions the HUD on a 640x480 canvas. Map that
// layer and its clipping rectangles together; never adjust scene matrices.
struct Canvas {
    float x, w;
    constexpr float Map(float px, float width) const { return x + px * (w / width); }
};
constexpr Canvas Layout(float output, bool wide, unsigned w, unsigned h,
                        uint32_t fvf, bool textured, bool linear, bool from_target) {
    if (fvf != 0x144 || w != 640 || h != 480 || !wide || !textured || linear || from_target)
        return {0, output};
    return {output * 0.125f, output * 0.75f};
}
}  // namespace thps
