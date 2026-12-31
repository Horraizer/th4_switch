
// The font loader has already decoded its file to a temporary linear
// buffer here. It frees the buffer as soon as the swizzle call returns.
#include "switch_prompts.h"
#include "app/app.h"

X86_EXTERN_FUNC(__imp__sub_00034670);
X86_FUNC(sub_00034670) {
    if (kernel::R32(ctx.esp) == 0x35143 && kernel::R32(ctx.esp + 12) == 256 &&
        kernel::R32(ctx.esp + 16) == 64 && kernel::R32(ctx.esp + 20) == 8) {
        const uint32_t src = kernel::R32(ctx.esp + 8);
        if (src && thps::SwitchPrompts(static_cast<uint8_t*>(kernel::HostPtr(src)), 256*64)) {
            LOGR("THPS4: Switch button font active");
        }
    }
    __imp__sub_00034670(ctx, base);
}

// The in-memory PRX table is already decompressed when scripts are loaded.
// The game computes the same aligned pointer after the lookup returns.
X86_EXTERN_FUNC(__imp__sub_000FA060);
X86_FUNC(sub_000FA060) {
    const bool loading = kernel::R32(ctx.esp) == 0xFA8BC;
    __imp__sub_000FA060(ctx, base);
    uint32_t entry = ctx.eax;
    if (!loading || !entry || kernel::R32(entry + 4) != 0) return;
    uint32_t size = kernel::R32(entry);
    uint32_t src = (entry + kernel::R16(entry + 8) + 0x1b) & ~15u;
    if (thps::PromptText(static_cast<uint8_t*>(kernel::HostPtr(src)), size))
        LOGR("THPS4: Switch prompt table %u", size);
}

// Sample menu and gameplay cameras from the actual Xbox SetScreen path.
// Only the silent PC tests need this hook. Nothing modifies the projection.
#ifndef __SWITCH__
X86_EXTERN_FUNC(__imp__sub_0003BD50);
X86_FUNC(sub_0003BD50) {
    static bool logged = false, gameplay = false;
    if (!gameplay) {
        float fov = kernel::G<float>(ctx.esp + 12);
        float aspect = kernel::G<float>(ctx.esp + 16);
        if (fov > 30 && fov < 120 && std::fabs(aspect - (app::Widescreen() ? 16.f/9 : 4.f/3)) < 0.001f) {
            gameplay = std::fabs(fov - (app::Widescreen() ? 88.18f : 72.f)) < 0.05f;
            if (!logged || gameplay) LOGR("THPS4: fullscreen camera %.4f fov %.2f", aspect, fov);
            logged = true;
        }
    }
    __imp__sub_0003BD50(ctx, base);
}
#endif
