#include "gpu/depth_bias.h"
#include <cstdio>
#include <limits>

struct Point { float x, y, z; };

int main() {
    gpu::State s{};
    constexpr float z24 = 16777215.0f;
    s.zscale = z24;
    auto set = [&](uint32_t method, float v) {
        std::memcpy(&s.simple[method >> 2], &v, sizeof(v));
    };
    auto bias = [&](float k) { return gpu::PolygonOffset::Read(s, z24, k); };
    set(gpu::kMDepthOffset, -4);
    set(gpu::kMSlopeScale, -2);
    if (bias(1).units != 0 || bias(1).slope != 0) return 1;
    s.simple[gpu::kMSolidOffsetEnable >> 2] = 1;
    const Point a{0,0,10030}, b{4,0,10094}, c{0,1,10032};
    auto rx = bias(1);
    if (rx.units != -4 || rx.slope != -2 || rx.ForTriangle(a,b,c,0.25f) != -36 ||
        rx.ForTriangle(a,c,b,-0.25f) != -36) return 2;
    auto z = gpu::PolygonOffset::Quantize;
    // Unbiased fragments lose to the pavement. The projected shadow can
    // darken that pavement but must still fail against a nearer skater.
    if (z(a.z,0,z24) <= 10000 || z(a.z,rx.ForTriangle(a,b,c,0.25f),z24) > 10000 ||
        z(a.z,rx.ForTriangle(a,b,c,0.25f),z24) <= 9900) return 3;
    if (z(1,-4,z24) != 0 || z(z24,4,z24) != 16777215) return 4;
    const Point d{0,1,10065};
    if (rx.ForTriangle(a,b,d,0.25f) != -74) return 5;
    for (float k : {1.5f, 2.25f}) {
        const Point u{4*k,0,b.z}, v{0,k,c.z};
        auto host = bias(k);
        if (host.units != -4 || host.slope != -2*k ||
            std::fabs(host.ForTriangle(a,u,v,0.25f/(k*k))+36) > 0.001f) return 6;
    }
    set(gpu::kMDepthOffset,4);
    set(gpu::kMSlopeScale,2);
    if (bias(1).ForTriangle(a,b,c,0.25f) != 36) return 7;
    s.zscale=65535;
    if (bias(1).units != 1024 || gpu::PolygonOffset::Read(s,65535,1).units != 4) return 8;
    set(gpu::kMDepthOffset,std::numeric_limits<float>::quiet_NaN());
    set(gpu::kMSlopeScale,std::numeric_limits<float>::infinity());
    if (bias(1).units || bias(1).slope) return 9;
    std::puts("PASS disabled, receiver, caster, occlusion, both axes, winding, D16/D24, handheld/docked, finite");
}
