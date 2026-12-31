// D3DX point transform used in 4928 sphere visibility and shadow tests.
// Keep the guest math order and rounding. Both visible and popped x87
// slots matter. Fall back before any writes on exceptional output or a
// potential transition between guest address windows.
X86_EXTERN_FUNC(__imp__sub_0012628D);

template<bool PC24>
static inline void TransformPoint(X86Context& ctx, uint8_t* base) {
    const uint32_t first = ctx.esp + 4;
    if ((first & 0x03ffffffu) > 0x03fffff4u) {
        __imp__sub_0012628D(ctx, base);
        return;
    }
    uint32_t args[3];
    const auto* frame = base + thps_va(first);
    std::memcpy(args, frame, sizeof(args));
    const auto [dst, src, mat] = args;
    if ((src & 0x03ffffffu) > 0x03fffff4u ||
        (mat & 0x03ffffffu) > 0x03ffffc0u ||
        (dst & 0x03ffffffu) > 0x03fffff0u) {
        __imp__sub_0012628D(ctx, base);
        return;
    }
    float point[3];
    std::memcpy(point, base + thps_va(src), sizeof(point));
    const double x = point[0], y = point[1], z = point[2];
    float m[16], out[4];
    std::memcpy(m, base + thps_va(mat), sizeof(m));
    const auto p = [](double a) {
        return PC24 ? double(float(a)) : a;
    };
    double zz[4], r[4];
    for (unsigned i=0; i<4; ++i) {
        zz[i] = p(z * m[i+8]);
        const double xy = p(p(x * m[i]) + p(y * m[i+4]));
        r[i] = p(p(xy + zz[i]) + m[i+12]);
        out[i] = float(r[i]);
    }
    if (!(std::isfinite(out[0]) && std::isfinite(out[1]) &&
          std::isfinite(out[2]) && std::isfinite(out[3]))) {
        __imp__sub_0012628D(ctx, base);
        return;
    }
    ctx.top &= 7;
    zz[3] = m[15];
    if (!ctx.top) {
        std::memcpy(ctx.st, zz, sizeof(zz));
        std::memcpy(ctx.st+4, r, sizeof(r));
    } else {
        for (unsigned i=0; i<4; ++i) {
            X87_ST(i) = zz[i];
            X87_ST(i+4) = r[i];
        }
    }
    std::memcpy(base + thps_va(dst), out, sizeof(out));
    ctx.ecx = dst;
    ctx.edx = mat;
    std::memcpy(&ctx.eax, frame, 4);  // destination can overlap the argument
    ctx.esp += 16;
}

X86_FUNC(sub_0012628D) {
    if (ctx.fcw & 0x300) TransformPoint<false>(ctx, base);
    else TransformPoint<true>(ctx, base);
}
