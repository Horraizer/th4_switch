"""Narrow only the pre-composite idle in the pinned XDK 4928 frame loop."""
from hashlib import sha256

PINS = {
    9: ("000296D0", "5dfb7cc576be15bb4b3affc4123eae74436b723b5dc405043ae0f4b771c75949"),
    17: ("0003B9B0", "e488d8974deab7062f6a45e33e9d8d7f6449a505fba213b29ea7f3ec4ed7ba9f"),
    26: ("000567A0", "4deef1836bc0bf99fcd785e0c929b0d315d766a62edda1c0e2ca2bca7b3c9a2c"),
    89: ("001183A0", "d5b57b5ebf30cfa9cf6fea19131e56d538dcafe9b92403cdade6e00617bc76b9"),
}


def check(unit, text):
    name, expected = PINS[unit]
    i = text.index("X86_FUNC(__imp__sub_" + name + ")")
    j = text.index("X86_WEAK_FUNC(sub_" + name + ",", i)
    if sha256(text[i:j].encode("ascii")).hexdigest() != expected:
        raise ValueError("Changed blend caller " + name)


CHECK = """// The SDK tail-jumps. 3BA30 reserved 0x70 bytes above its call.
static bool BlendSite24(const X86Context& ctx) {
    const uint32_t sp = ctx.esp;
    return sp - mem::kStackBase <= mem::kStackSize - 0x78u && !(sp & 3) &&
           mem::IsCommitted(sp) && R32(sp) == 0x3ba52u;
}

static uint32_t BlendSource24(const X86Context& ctx) {
    const uint32_t sp = ctx.esp;
    if (!mem::IsCommitted(sp + 0x74) ||
        R32(sp + 0x74) != 0x297a2u || !R32(0x25bd84) || R32(0x25bd88) <= 1) return 0;
    const uint32_t src = R32(0x25baa4), dst = R32(0x25ba9c), z = R32(0x25baa0);
    if (!src || !dst || !z || dst != g_buffers[1] || z != g_depth ||
        Dev(kDevRenderTarget) != src || Dev(kDevDepth) != z ||
        g_state.rt.header != src || g_state.zs.header != z) return 0;
    for (uint32_t h : {src, dst, z}) {
        if ((h & 3) || h > 0xffffffe8u || !mem::IsCommitted(h) || !mem::IsCommitted(h + 23) ||
            (R32(h) & 0x70000) != 0x50000 || !(R32(h) & 0xffff)) return 0;
    }
    const auto a = SurfaceOf(src), b = SurfaceOf(dst), d = SurfaceOf(z);
    if (a.data != g_state.rt.data || a.format != g_state.rt.format || a.size != g_state.rt.size ||
        d.data != g_state.zs.data || d.format != g_state.zs.format || d.size != g_state.zs.size ||
        a.format != 0x11e29 || (b.format != 0x11e21 && b.format != 0x11221) ||
        (d.format != 0x12e21 && d.format != 0x13021)) return 0;
    // Accept only canonical physical offsets and entire live allocations.
    // Never let a VA mirror, a suballocation or an overlapping range through.
    auto valid = [](const gpu::Surface& s, uint32_t pitch) {
        return s.size == (639u | (479u << 12) | ((pitch / 64 - 1) << 24)) &&
               s.data && s.data <= mem::kPhysicalSize - pitch * 480 &&
               mem::AllocationSize(mem::VirtualFromPhysical(s.data)) >= pitch * 480;
    };
    const uint32_t zp = d.format == 0x13021 ? 1280 : 2560;
    if (!valid(a, 2560) || !valid(b, 2560) || !valid(d, zp)) return 0;
    auto separate = [](uint32_t x, uint32_t y, uint32_t pitch) {
        return x + 2560 * 480 <= y || y + pitch * 480 <= x;
    };
    if (!separate(a.data, b.data, 2560) || !separate(a.data, d.data, zp) ||
        !separate(b.data, d.data, zp)) return 0;
    return mem::VirtualFromPhysical(a.data);
}

static void BlendIdle24(const X86Context& ctx) {
    const uint32_t data = BlendSource24(ctx);
#ifndef __SWITCH__
    if (std::getenv("THPS_VERIFY_REVERT"))
        LOGR("verified blend24 source %08X rt %08X fmt %08X size %08X zs %08X",
             data, g_state.rt.header, g_state.rt.format, g_state.rt.size, g_state.zs.format);
#endif
    if (data) g_backend->FlushBlend24(data);
    else g_backend->Flush();
}

"""

THREAD = """    void FlushBlend24(uint32_t data) override {
#ifndef __SWITCH__
        const bool reference = std::getenv("THPS_REFERENCE_REVERT") != nullptr;
        if (std::getenv("THPS_VERIFY_REVERT"))
            LOGR("verified blend24 frame %u blocked %u reference %u marker %u",
                 audit_frame_, exposed24_, unsigned(reference), unsigned(!reference && !exposed24_));
#else
        constexpr bool reference = false;
#endif
        if (reference || exposed24_) {
            Flush();
            return;
        }
        // Keep the batch boundary and all guest-memory consumption. This
        // marker does not certify a GPU idle, even on an empty successor.
        Cmd c{Op::Flush};
        c.a = data;
        cur_->cmds.push_back(c);
        idle_batch_ = 0;
        Wait(Submit(), WaitFor::Flush, "blend24");
    }

"""

DEKO = """    void SubmitBlend24(uint32_t data) override {
        DK_GATE();
        const Target* t = draw_rt_;
        bool safe = core_.WorkOpen() && rendering_ && t && t->drawn && !t->depth &&
                    rend_color_ == &t->img && t->data == data && t->gfmt == 0x11e29 &&
                    t->gw == 640 && t->gh == 480 && t->bytes == 640 * 480 * 4;
        if (safe) {
            std::lock_guard lock(late_lock_);
            for (const auto& entry : late_)
                for (uint64_t w : entry.second.work)
                    if (w > completed_) safe = false;
        }
        if (!safe) {
            Submit(true);
            return;
        }
        // Finish every engine before the next pass and invalidate caches.
        // The slot fence, not CPU replay completion, governs GPU lifetimes.
        Hazard(true);
        Submit(false);
        LOG_FIRST(1, "deko3d: blend24 barrier and asynchronous submit");
    }
"""


def runtime(path, text, edit):
    if path == "gpu/backend.h":
        a = "    virtual void FlushProjectionScratch() { Flush(); }"
        return edit(text, a, a + """
    virtual void FlushBlend24(uint32_t) { Flush(); }
    virtual void SubmitBlend24(uint32_t) { Flush(); }""")
    if path == "xdk/d3d8.cpp":
        a = "// 0x444E6 allocates a format-only descriptor."
        text = edit(text, a, CHECK + a)
        a = "if (g_backend && ProjectionScratch16(ctx)) g_backend->FlushProjectionScratch();"
        return edit(text, a, a + "\n    else if (g_backend && BlendSite24(ctx)) BlendIdle24(ctx);")
    if path != "gpu/render_thread.cpp":
        return text
    a = "    unsigned scratch_saved_ = 0, scratch_kept_ = 0;"
    text = edit(text, a, THREAD + a)
    a = "    uint64_t fenced_batch_ = 0;"
    text = edit(text, a, a + "\n    unsigned exposed24_ = 0;")
    a = "        idle_batch_ = submitted + 1;"
    text = edit(text, a, a + "\n        exposed24_ = 0;")
    for a, bit in (("uint32_t Fence() override {", 1),
                   ("void ClearReport() override {", 2),
                   ("void GetReport(uint32_t report) override {", 2),
                   ("void SyncLate(uint32_t data) override {", 4),
                   ("Cmd c{Op::Sync};", 4)):
        text = edit(text, a, a + f" exposed24_ |= {bit};")
    return edit(text, "case Op::Flush: inner_->Flush(); break;", """case Op::Flush:
                if (c.a) inner_->SubmitBlend24(c.a);
                else inner_->Flush();
                break;""")


def deko(text, edit):
    a = "    void Flush() override {\n        DK_GATE();\n        Submit(true);\n    }\n"
    return edit(text, a, a + DEKO)
