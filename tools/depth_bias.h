#pragma once
#include <algorithm>
#include <cmath>
#include <cstring>
#include "gpu/state.h"

namespace gpu {

// The Xbox constants are in guest depth units and guest screen pixels.
// The source draw can be a shadow caster (+) or a projected receiver (-).
struct PolygonOffset {
    float units = 0;
    float slope = 0;

    static PolygonOffset Read(const State& s, float target_max, float pixel_scale) {
        if (!s.simple[kMSolidOffsetEnable >> 2] || !(s.zscale > 0)) return {};
        auto value = [&](uint32_t method) {
            float v;
            std::memcpy(&v, &s.simple[method >> 2], sizeof(v));
            return std::isfinite(v) ? v : 0.0f;
        };
        const float units = std::round(value(kMDepthOffset) * (target_max / s.zscale));
        const float slope = value(kMSlopeScale) * pixel_scale;
        return {std::isfinite(units) ? units : 0.0f, std::isfinite(slope) ? slope : 0.0f};
    }

    // dz/dx and dz/dy on the clipped triangle's plane in screen coordinates.
    template<class V>
    float ForTriangle(const V& a, const V& b, const V& c, float inv_area) const {
        if (slope == 0) return units;
        const float dx = ((b.z-a.z)*(c.y-a.y) - (c.z-a.z)*(b.y-a.y)) * inv_area;
        const float dy = ((c.z-a.z)*(b.x-a.x) - (b.z-a.z)*(c.x-a.x)) * inv_area;
        const float bias = units + slope * std::max(std::fabs(dx), std::fabs(dy));
        return std::isfinite(bias) ? bias : units;
    }

    // Clip in the original range first. Apply bias only to the depth test
    // and stored depth, never to texture coordinates or the stencil byte.
    static uint32_t Quantize(float z, float bias, float top) {
        return uint32_t(std::clamp(z + bias, 0.0f, top));
    }
};
}  // namespace gpu
