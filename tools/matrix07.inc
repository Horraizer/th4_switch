// The row-major 4928 matrix path. The guest has already saved registers
// and handled a shared right operand. Keep the translated loop for partial
// overlap, mirror boundaries and non-finite values.
if ((ctx.fcw & 0x300) && (ctx.ebx & 0x03ffffffu) <= 0x03ffffc0u &&
    (ctx.ecx & 0x03ffffffu) <= 0x03ffffc0u && (ctx.edx & 0x03ffffffu) <= 0x03ffffc0u) {
    const uint32_t dst = thps_va(ctx.ebx);
    const uint32_t left = thps_va(ctx.ecx);
    const uint32_t right = thps_va(ctx.edx);
    if ((dst == left || dst - left + 63u >= 127u) && dst - right + 63u >= 127u) {
        float a[16], b[16], out[16];
        std::memcpy(a, base + left, sizeof(a));
        std::memcpy(b, base + right, sizeof(b));
        double p0 = 0, p3 = 0, odd = 0, total = 0;
        for (unsigned i = 0; i < 16; i += 4) {
            for (unsigned j = 0; j < 4; ++j) {
                p0 = double(a[i]) * b[j];
                const double p1 = double(a[i + 1]) * b[j + 4];
                const double p2 = double(a[i + 2]) * b[j + 8];
                p3 = double(a[i + 3]) * b[j + 12];
                odd = p1 + p3;
                total = (p2 + p0) + odd;
                if (!std::isfinite(total)) goto loc_00126AED;
                out[i + j] = float(total);
            }
        }
        // Four rows move TOP by sixteen. Even the popped slots are
        // observable by the next guest call.
        ctx.top &= 7;
        X87_ST(0) = a[15];
        X87_ST(1) = a[14];
        X87_ST(2) = a[13];
        X87_ST(3) = a[12];
        X87_ST(4) = p0;
        X87_ST(5) = p3;
        X87_ST(6) = odd;
        X87_ST(7) = total;
        std::memcpy(base + dst, out, sizeof(out));
        ctx.ecx += 64;
        goto loc_00126B37;
    }
}
