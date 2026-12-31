// Full-precision visibility test. Inputs are invariant until the first
// hit. Keep the guest plane order and strict comparison, then restore
// the last x87 result and return through the original hit/miss code.
if ((ctx.fcw & 0x300) && ctx.ebx <= 64) {
    const double x = X86_MEMF32(ctx.esp + 0x10);
    const double y = X86_MEMF32(ctx.esp + 0x14);
    const double z = X86_MEMF32(ctx.esp + 0x18);
    const double limit = X86_MEMF32(ctx.esp + 0x0c);
    if (!std::isfinite(limit)) goto loc_0003A3A4;
    for (uint32_t i = 0; i < ctx.ebx; ++i) {
        for (uint32_t j = 0; j < 5; ++j) {
            const uint32_t p = ctx.edi + 92*i + 16*j;
            const double yy = y * X86_MEMF32(p);
            const double zx = z * X86_MEMF32(p+4) + x * X86_MEMF32(p-4);
            const double d = (zx + yy) - X86_MEMF32(p+8);
            // Restart before committing any state on unusual plane data.
            if (!std::isfinite(d)) goto loc_0003A3A4;
            const bool inside = d < limit;
            if (inside && j < 4) continue;
            if (!inside && i+1 < ctx.ebx) break;

            X87_ST(7) = d;
            X87_ST(6) = yy;
            x87_compare(ctx, d, limit);
            ctx.eax = (ctx.eax & 0xffff0000u) | x87_status(ctx);
            ctx.ecx = p;
            ctx.edx = j;
            ctx.esi = i;
            if (inside) goto thps_occ_hit;
            goto loc_0003A411;
        }
    }
}
