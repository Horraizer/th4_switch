#pragma once
#include <fstream>
#include <unordered_set>
#include "gpu/vertex.h"
#include "gpu/depth_bias.h"
#include "gpu/shaders.h"

namespace sample {
using namespace gpu;
#include "shader_source.inc"
#include "post.inc"

inline void Write(const std::string& src, const char* entry, bool vertex) {
    const uint64_t seed = Hash(entry, std::strlen(entry), vertex ? 1 : 2);
    const uint64_t hash = Hash(src.data(), src.size(), seed);
    char name[80];
    std::snprintf(name, sizeof(name), "hlsl/%016llx.%c.%s.hlsl", (unsigned long long)hash, vertex ? 'v' : 'p', entry);
    std::ofstream out(name, std::ios::binary);
    out << src;
    if (!out) std::abort();
}
inline void Begin() {
    std::filesystem::create_directories("hlsl");
    if (harness::Env("REF") || std::filesystem::exists("snap")) return;
    g_native_polygons = true;
    g_packed_strides = true;
    for (auto text : {kBlitHlsl, kDepthHlsl}) {
        Write(text, "vs", true);
        Write(text, "psmain", false);
    }
    Write(kUiHlsl, "ui_vs", true);
    Write(kUiHlsl, "ui_ps", false);
    Write(kPostHlsl, "post_vs", true);
    Write(kPostHlsl, "fxaa_ps", false);
    Write(kPostHlsl, "rcas_ps", false);
    for (const char* entry : {"edge_vs", "edge_ps", "weight_vs", "weight_ps", "blend_vs", "blend_ps"}) {
        Write(kSmaaHlsl, entry, std::strstr(entry, "_vs") != nullptr);
    }
}

inline void Observe(const State& s, uint32_t prim, uint32_t start, uint32_t count, const uint8_t* indices) {
    // Sample representative draws with ordinary guest textures. Render-target
    // aliases, physical formats, blending and scanout require a Switch.
    if (!gpu::g_native_polygons.load()) return;
    static const bool dense = std::getenv("THPS_ALL_DRAWS") != nullptr;
    if (!dense && harness::g_frames > 24 && harness::g_frames % 15) return;
    static std::unordered_set<uint64_t> vertex, pixel;
    static Assembled a;
    if (!Assemble(s, prim, start, count, indices, a)) return;
    auto sh = ClassifyShaders<DrawShadersT<int>>(s, a);
    if (sh.prog) EnsureProgramHash(s);
    if (vertex.insert(VertexKey(s, a, sh)).second) {
        auto src = VertexHlsl(s, a, sh);
        const char* entry = "main";
        if (a.topology == Topology::Points) {
            auto points = PointsHlsl(src);
            if (!points.empty()) {
                src = std::move(points);
                entry = "main_points";
            }
        }
        Write(src, entry, true);
    }
    static const bool audit = std::getenv("THPS_VERIFY_SHADOWS") != nullptr;
    static uint32_t map = 0;
    static uint64_t frame = 0;
    static bool reported = false;
    if (audit && !reported && s.zs.header && s.rs[kRsZEnable] && !s.simple[kMColorWriteEnable >> 2] &&
        s.simple[kMZWriteEnable >> 2] && a.topology == Topology::Triangles) {
        auto caster = PolygonOffset::Read(s, 16777215.f, 1.5f);
        if (caster.units > 0 && caster.slope > 0) {
            map = mem::VirtualFromPhysical(s.zs.data);
            frame = harness::g_frames.load();
        }
    }
    TexInfo info[4] = {};
    for (int i = 0; i < 4; ++i) {
        TextureDesc tex;
        if (!s.textures[i] || !Describe(s.textures[i], tex)) continue;
        info[i].kind = TextureKind(tex);
        info[i].rect = tex.linear;
        if (Format(tex.format).depth) info[i].shadow = ShadowDepthKind(tex.format);
        if (audit && !reported && i == 1 && info[i].shadow && map && frame == harness::g_frames.load() &&
            tex.data == map && s.rt.header && s.zs.header && s.rs[kRsZEnable] && s.simple[kMColorWriteEnable >> 2] &&
            !s.simple[kMZWriteEnable >> 2] && a.topology == Topology::Triangles && s.rs[kRsShadowFunc] == 0x206) {
            const auto handheld = PolygonOffset::Read(s, 16777215.f, 1.5f);
            const auto docked = PolygonOffset::Read(s, 16777215.f, 2.25f);
            if (handheld.units < 0 && handheld.slope < 0 && docked.units == handheld.units &&
                docked.slope < handheld.slope) {
                LOGR("THPS4: threaded shadow pair map=%ux%u compare=%03X units=%.1f slopes=%.1f/%.1f",
                     tex.width,tex.height,s.rs[kRsShadowFunc],handheld.units,handheld.slope,docked.slope);
                reported = true;
            }
        }
    }
    auto pk = MakePixelKey(s, info);
    if (pixel.insert(Hash(&pk, sizeof(pk))).second) Write(PixelHlsl(pk), "main", false);
}
}
