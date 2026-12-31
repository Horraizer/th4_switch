// Fast device references for the pinned 4928 ABI. The common buffer
// path only adjusts the internal count. Preserve the guest call's
// stack writes and last target, even though the caller restores ESP.
static_assert(SYM(D3D_InternalAddRef) == 0x116110 && SYM(D3D_InternalRelease) == 0x1162a0);
static_assert(!hle::Find("D3D_InternalAddRef").mapped && !hle::Find("D3D_InternalRelease").mapped);

template<bool Add>
static inline bool TryDeviceRef(X86Context& ctx, uint32_t res) {
    const uint32_t bottom = ctx.esp - 12;
    // A guest argument or saved ESI could alias the reference word.
    if ((bottom & 0x03ffffffu) > 0x03fffff4u ||
        thps_va(res) - thps_va(bottom) + 3u < 15u) return false;
    const uint32_t common = R32(res);
    if ((common & 0x70000u) == 0x50000u) return false;  // parent surface
    if (!Add && (common & 0x78ffffu) == 0x80000u) return false;  // may free
    // The complete frame already passed the window and alias checks.
    // Translate it once. AddRef does not touch the saved-ESI slot.
    const uint32_t frame[] = {ctx.esi, 0xfffffff0u, res};
    std::memcpy(static_cast<uint8_t*>(HostPtr(bottom)) + (Add ? 4 : 0),
                frame + (Add ? 1 : 0), Add ? 8 : 12);
    ctx.last_icall = Add ? SYM(D3D_InternalAddRef) : SYM(D3D_InternalRelease);
    W32(res, Add ? common + 0x80000u : common - 0x80000u);
    return true;
}
