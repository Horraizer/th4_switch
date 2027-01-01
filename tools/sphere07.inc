// View-space sphere after the original point transform. Keep the near,
// vertical and horizontal tests in order, including equality. On unusual
// inputs resume the translated code before any side effects.
if ((ctx.fcw & 0x300) && (ctx.esp - 0x2699f0u + 39u > 30u)) {
    // XYZ and radius are at offsets 0, 4, 8 and 24 from the projected
    // center. A single stack translation suffices unless the guest
    // bank changes. At an edge let the original operations remap each load.
    const uint32_t start20 = ctx.esp + 12u;
    if ((start20 & 0x03ffffffu) > 0x04000000u - 28u) goto thps_sphere_slow;
    const auto* center20 = base + thps_va(start20);
    auto read20 = [&](unsigned at) {
        float v;
        std::memcpy(&v, center20 + at, sizeof(v));
        return double(v);
    };
    const double radius = read20(24);
    const double z = read20(8);
    const double near_z = X86_MEMF32(0x25bb80u);
    const double distance = radius - z;
    if (!std::isfinite(distance) || !std::isfinite(near_z)) goto thps_sphere_slow;

    // FNSTSW sees the stack depth at the comparison, before cleanup.
    unsigned depth = 0;
    double lhs = distance, rhs = near_z;
    double st7 = distance, st6 = 0, st5 = 0;
    bool visible = false;
    if (distance >= near_z) {
        const double a = X86_MEMF32(0x25bc58u) * z;
        const double b = double(X86_MEMF32(0x25bc60u)) * read20(4);
        if (!std::isfinite(a + b)) goto thps_sphere_slow;
        st7 = a;
        st6 = b;
        st5 = b + a;
        lhs = st5;
        rhs = radius;
        depth = 2;
        if (st5 <= radius) {
            st7 = b;
            st6 = a - b;
            st5 = radius;
            lhs = radius;
            rhs = st6;
            depth = 1;
            if (radius >= st6) {
                const double c = X86_MEMF32(0x25bc54u) * z;
                const double d = double(X86_MEMF32(0x25bc5cu)) * read20(0);
                if (!std::isfinite(c - d)) goto thps_sphere_slow;
                st7 = c;
                st6 = d;
                st5 = c - d;
                lhs = st5;
                rhs = radius;
                depth = 2;
                if (st5 <= radius) {
                    st6 = d + c;
                    st5 = radius;
                    lhs = radius;
                    rhs = st6;
                    depth = 1;
                    visible = lhs >= rhs;
                }
            }
        }
    }
    X86_MEMF32(0x2699f0u) = float(-z - radius);
    ctx.top &= 7;
    X87_ST(7) = st7;
    if (depth) {
        X87_ST(6) = st6;
        X87_ST(5) = st5;
    }
    x87_compare(ctx, lhs, rhs);
    const unsigned top = ctx.top;
    ctx.top = (top - depth) & 7;
    ctx.eax = (ctx.eax & 0xffff0000u) | (x87_status(ctx) & 0xff00u) | uint32_t(visible);
    ctx.top = top;
    ctx.esp += 0x20;
    return;
}
thps_sphere_slow:
