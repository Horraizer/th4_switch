"""THPS4 XDK 4928 clipping scratch lifetime and two repeated-byte writes."""
from hashlib import sha256

# Check the constructor, destructor, subdivision function, both emitted
# callers, stack reset and the tail jump into the D3D HLE before specializing.
PINS = {
    14: {
        "000375E0": "878b81fb16a36904fe7e225077c7aba35853a340e6ef3f9c01f46d989732d2bd",
        "00037630": "acd5242a6a20216504e623c91198a5389d4ecb6b34abb840799b10a0649c4ec2",
    },
    19: {
        "00042BE0": "ed91e066b53aa5b6499383a0b1e959cc64f24c29d471e224b5f5f7361cf3e4e2",
        "00043DE0": "d4162873b69ac2931ba832eea8c411945f1ca2b5e5d822b44f7099acbb380559",
        "000440B9": "1e38dc1ff023e0dcf5cda7408359a49b673991300009e308850ec15f6dcaa76b",
    },
    27: {"00059120": "31e1fdfcc458b440f1d1186bef57f054936f03692dfbeb54abff1d380fd64e92"},
    89: {"001183A0": "d5b57b5ebf30cfa9cf6fea19131e56d538dcafe9b92403cdade6e00617bc76b9"},
}

# Leave REP STOSD semantics alone for all other sites, backwards copies,
# alias boundaries and non-uniform patterns. Never omit either fill.
FILLS = {19: ("000444CE", 2048, 0, 2), 27: ("0005913D", 4096, 3, 1)}


def replacement(unit):
    addr, count, byte, copies = FILLS[unit]
    label = f"\t// {addr} rep stosd\n"
    before = label + "\t{ x86_rep_stos(ctx, base, 4); }"
    after = label + f"""    if (!ctx.df && ctx.ecx == {count}u && ctx.eax == 0x{byte*0x01010101:08X}u &&
        (ctx.edi & 0x03ffffffu) <= 0x04000000u - {count*4}u) {{
        std::memset(base + thps_va(ctx.edi), {byte}, {count*4}u);
        ctx.edi += {count*4}u;
        ctx.ecx = 0;
    }} else {{
        x86_rep_stos(ctx, base, 4);
    }}"""
    return before, after, copies


def overlay(unit, text):
    if unit in FILLS:
        before, after, copies = replacement(unit)
        text = text.replace(after, before)
        if text.count(before) != copies:
            raise ValueError("Unexpected scratch fill count")
    for address, expected in PINS[unit].items():
        start = text.index("X86_FUNC(__imp__sub_" + address + ")")
        end = text.index("X86_WEAK_FUNC(sub_" + address + ",", start)
        if sha256(text[start:end].encode("ascii")).hexdigest() != expected:
            raise ValueError("Changed projection function " + address)
    return text.replace(before, after) if unit in FILLS else text


CHECK = """// 0x444E6 allocates a format-only descriptor. 0x42BE0 writes triangles
// into a separate CPU scratch array. Surviving vertices are copied out
// before 0x44670 destroys this descriptor. Neither allocation is a draw
// source. Keep the destructor, stream query and all reference operations.
static bool ProjectionScratch16(const X86Context& ctx) {
    const uint32_t sp = ctx.esp, obj = ctx.esi;
    // ESI, EBX and ECX were pushed by 0x37630. The SDK tail-jumps.
    if (sp - 0xd0000000u > 0x10000000u - 0x94u ||
        R32(sp) != 0x3763au || R32(sp + 16) != 0x44675u) return false;
    if (obj - 0x80000000u > 0x04000000u - 0x8cu ||
        obj != ctx.ecx || obj != ctx.edi || obj != R32(sp + 12) ||
        obj != R32(sp + 0x4c)) return false;
    const uint32_t base = R32(sp + 0x90), used = R32(sp + 0x44) - base;
    if (base - 0x80000000u > 0x04000000u - 0x2000u ||
        used > 0x2000u || used % 0x48u) return false;
    return R32(obj) == 0xff10000cu && R32(obj + 0x0c) == 1 &&
           !R32(obj + 0x18) && !R32(obj + 0x30) && !R32(obj + 0x34) &&
           !R32(obj + 0x38) && !R32(obj + 0x84) && !R32(obj + 0x88);
}

"""

METHOD = """    unsigned scratch_saved_ = 0, scratch_kept_ = 0;
    unsigned scratch_total_ = 0, scratch_frames_ = 0, scratch_peak_ = 0, scratch_fallback_ = 0;
    void FlushProjectionScratch() override {
        // Match only the initial state and clear after Present. No
        // intervening submission, draw, readback or exposed fence.
        const auto& q = cur_->cmds;
#ifndef __SWITCH__
        static const bool reference = std::getenv("THPS_REFERENCE_REVERT") != nullptr;
#else
        constexpr bool reference = false;
#endif
        if (!reference && last_present_ && cur_->id == last_present_ + 1 &&
            fenced_batch_ != cur_->id && q.size() == 2 &&
            q[0].op == Op::State && q[1].op == Op::Clear) {
            ++scratch_saved_;
            return;
        }
        ++scratch_kept_;
        Flush();
    }

"""

AUDIT = """        if (scratch_saved_ || scratch_kept_) {
#ifndef __SWITCH__
            if (audit_idle)
                LOGR("verified projection frame %u: %u saved %u retained",
                     audit_frame_ - 1, scratch_saved_, scratch_kept_);
#endif
            scratch_total_ += scratch_saved_;
            scratch_fallback_ += scratch_kept_;
            ++scratch_frames_;
            scratch_peak_ = std::max(scratch_peak_, scratch_saved_);
            scratch_saved_ = scratch_kept_ = 0;
        }
"""


def runtime(path, text, edit):
    if path == "gpu/backend.h":
        a = "    virtual void Flush() = 0;"
        return edit(text, a, a + "\n    virtual void FlushProjectionScratch() { Flush(); }")
    if path == "xdk/d3d8.cpp":
        a = """HLE_STDCALL(D3D_KickOffAndWaitForIdle, 0) {
    std::lock_guard<std::recursive_mutex> lock(g_lock);
    if (g_backend) g_backend->Flush();"""
        return edit(text, a, CHECK + a.replace("if (g_backend)", """if (g_backend && ProjectionScratch16(ctx)) g_backend->FlushProjectionScratch();
    else if (g_backend)"""))
    if path != "gpu/render_thread.cpp":
        return text
    a = "    uint64_t idle_batch_ = 0;"
    text = edit(text, a, METHOD + a + "\n    uint64_t fenced_batch_ = 0;")
    text = edit(text, "Fence() override { idle_batch_ = 0;",
                "Fence() override { fenced_batch_ = cur_->id; idle_batch_ = 0;")
    a = "        if (++quad_frames_ == 600) {"
    text = edit(text, a, AUDIT + a)
    a = "            idle_waits_ = idle_repeats_ = 0;"
    return edit(text, a, a + """
            if (scratch_frames_)
                LOGR("cpu: projection scratch %u frames, %u waits avoided, peak %u, %u retained",
                     scratch_frames_, scratch_total_, scratch_peak_, scratch_fallback_);
            scratch_frames_ = scratch_total_ = scratch_peak_ = scratch_fallback_ = 0;""")
