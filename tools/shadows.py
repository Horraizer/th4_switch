"""Map the Xbox fill bias to the native depth target and the PC rasterizer."""
def deko(text, edit):
    text = edit(text, '#include "gpu/vertex.h"', '#include "gpu/vertex.h"\n#include "gpu/depth_bias.h"')
    first = text.index("        float bias = float(std::lround(Bits(SimpleState(s, kMDepthOffset))")
    last = text.index("    }\n    dkCmdBufBindRasterizerState", first)
    text = edit(text, text[first:last], """        const float scale = std::sqrt(float(draw_ds_->w) / draw_ds_->gw * float(draw_ds_->h) / draw_ds_->gh);
        const auto offset = PolygonOffset::Read(s, kDepth24Max, scale);
        if (offset.units != 0 || offset.slope != 0) {
            rs.depthBiasEnableMask = DkPolygonFlag_All;
            dkCmdBufSetDepthBias(cmd, offset.units, 0, offset.slope);
        }
""")
    # Report a real command pair once, after submission to the command buffer.
    # This is evidence of binding, not a pixel or timing measurement.
    text = edit(text, "    Target* draw_rt_ = nullptr;", """    bool shadow_logged_ = false;
    uint32_t shadow_map_ = 0;
    uint64_t shadow_frame_ = 0;
    Target* draw_rt_ = nullptr;""")
    anchor = "    if (timed_draws_slot_ == int(work_ % kSlots) && timed_draws_.size() < kTimedDraws) {"
    text = edit(text, anchor, """    if (!shadow_logged_ && draw_ds_ && SimpleState(s, kMSolidOffsetEnable)) {
        if (!SimpleState(s, kMColorWriteEnable) && SimpleState(s, kMZWriteEnable) &&
            s.rs[kRsZEnable] && Bits(SimpleState(s, kMDepthOffset)) > 0) {
            shadow_map_ = draw_ds_->data;
            shadow_frame_ = presents_;
        } else if (shadow_map_ && shadow_frame_ == presents_ && stages.rt[1] && stages.info[1].shadow &&
                   draw_rt_ && SimpleState(s, kMColorWriteEnable) && s.rs[kRsZEnable] &&
                   !SimpleState(s, kMZWriteEnable) && Bits(SimpleState(s, kMDepthOffset)) < 0) {
            auto it = targets_.find(TargetMapKey(shadow_map_, true));
            if (it != targets_.end() && stage_img_[1] == &it->second.img) {
                LOGR("THPS4: shadow pass recorded, depth %ux%u, target %ux%u, compare %03X, offset %.1f slope %.1f",
                     it->second.gw, it->second.gh, draw_rt_->w, draw_rt_->h, s.rs[kRsShadowFunc],
                     Bits(SimpleState(s, kMDepthOffset)), Bits(SimpleState(s, kMSlopeScale)));
                shadow_logged_ = true;
            }
        }
    }
""" + anchor)
    return text

def reference(text, edit):
    text = edit(text, '#include "gpu/vertex.h"', '#include "gpu/vertex.h"\n#include "gpu/depth_bias.h"')
    text = edit(text, "    bool stencil = zs.ok", """    const auto offset = zs.ok ? PolygonOffset::Read(s, s.zscale, 1) : PolygonOffset{};
    static const bool audit = std::getenv("THPS_VERIFY_SHADOWS") != nullptr;
    const bool receiver = audit && ztest && !zwrite && mat.info[1].shadow && cmask;
    uint32_t darker = 0, restored = 0, hidden = 0;
    bool stencil = zs.ok""")
    text = edit(text, "            float inv_area = 1 / area;", """            float inv_area = 1 / area;
            const float depth_bias = offset.ForTriangle(p0, p1, p2, inv_area);""")
    text = edit(text, "zi = uint32_t(std::floor(z));",
                "zi = PolygonOffset::Quantize(z, depth_bias, s.zscale);")
    text = edit(text, "                    if (ztest && !Passes(zfunc, zi, oz)) {", """                    if (ztest && !Passes(zfunc, zi, oz)) {
                        if (receiver) ++hidden;""")
    text = edit(text, "                    if (watched)", """                    if (receiver) {
                        const Vec old = rt.Load(uint32_t(x), uint32_t(y));
                        if (col[0]+col[1]+col[2] < old[0]+old[1]+old[2] - 0.01f) {
                            ++darker;
                            if (!Passes(zfunc, uint32_t(z), oz)) ++restored;
                        }
                    }
                    if (watched)""")
    text = edit(text, "    if (rt.ok && cmask) Written(rt.data, rt.End());", """    if (receiver && (darker || hidden))
        LOGR("THPS4: shadow pixels darker=%u restored=%u occluded=%u", darker, restored, hidden);
    if (rt.ok && cmask) Written(rt.data, rt.End());""")
    return text
