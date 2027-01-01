#pragma once
#include <array>
#include <cstdint>
#include <cstring>

namespace thps {
// The 4928 movie player submits four XYZRHW vertices. The guest always
// covers 640x480, including when its linear texture contains only 448 rows.
// Retain the player's half-texel UVs, color, depth and original storage.
struct MovieVertex {
    float x, y, z, rhw;
    uint32_t color;
    float u, v;
};
using MovieQuad = std::array<MovieVertex, 4>;
static_assert(sizeof(MovieQuad) == 112);

inline bool FitMovie(MovieQuad& quad, const void* src, bool wide) {
    std::memcpy(quad.data(), src, sizeof(quad));
    const float h = quad[2].v + 0.5f;
    if (h != 448.f && h != 480.f) return false;
    if (!wide && h == 480.f) return false;
    for (unsigned i = 0; i < 4; ++i) {
        const auto& p = quad[i];
        const float x = (i & 1) ? 640.f : 0.f;
        if (p.x != x || p.y != ((i & 2) ? 480.f : 0.f) ||
            p.u != x - 0.5f || p.v != ((i & 2) ? h - 0.5f : -0.5f))
            return false;
    }
    // The game clears the full target to black before each movie draw.
    // Account for the final display aspect in guest coordinates.
    // 640 / (16:9) = 360. Divide last to keep the 480-line edges exact.
    const float half_w = wide ? (320.f * 360.f) / h : 320.f;
    const float half_h = wide ? 240.f : h * 0.5f;
    for (unsigned i = 0; i < 4; ++i) {
        quad[i].x = 320.f + ((i & 1) ? half_w : -half_w);
        quad[i].y = 240.f + ((i & 2) ? half_h : -half_h);
    }
    return true;
}
}  // namespace thps
