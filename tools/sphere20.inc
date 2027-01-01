// Two double lanes keep the original multiply and add order per output.
// Both callers have performed the stack writes and checked the banks.
// Read the three point components only. There is no fourth input word.
    using Pair20 = double __attribute__((vector_size(16)));
    using Half20 = float __attribute__((vector_size(8)));
    using Bits20 = uint32_t __attribute__((vector_size(8)));
    float v20[3];
    std::memcpy(v20, base + thps_va(src), sizeof(v20));
    const Pair20 x20{v20[0], v20[0]}, y20{v20[1], v20[1]}, z20{v20[2], v20[2]};
    auto pair20 = [&](unsigned i) {
        Half20 f;
        std::memcpy(&f, base + thps_va(mat) + i * 4, sizeof(f));
        return __builtin_convertvector(f, Pair20);
    };
    const Pair20 last20 = pair20(14);
    const Pair20 z01 = z20 * pair20(8);
    const Pair20 z23 = z20 * pair20(10);
    const Pair20 p01 = ((x20 * pair20(0) + y20 * pair20(4)) + z01) + pair20(12);
    const Pair20 p23 = ((x20 * pair20(2) + y20 * pair20(6)) + z23) + last20;
    const Half20 f01 = __builtin_convertvector(p01, Half20);
    const Half20 f23 = __builtin_convertvector(p23, Half20);
    auto bad20 = [](Half20 v) {
        Bits20 u;
        std::memcpy(&u, &v, sizeof(u));
        return (u & 0x7f800000u) == 0x7f800000u;
    };
    const auto bad = bad20(f01) | bad20(f23);
    if (bad[0] | bad[1]) [[unlikely]] {
        return false;
    }
    // Preserve even popped x87 slots, including the translation in ST(3).
    ctx.top &= 7;
    const Pair20 tail{z23[0], last20[1]};
    const unsigned even = ctx.top & 6;
    // Rotate pairs on odd stack depth. All four writes start on
    // even slots so that no pair ever wraps past the x87 array.
    if (ctx.top & 1) {
        const Pair20 a{p23[1], z01[0]}, b{z01[1], tail[0]};
        const Pair20 c{tail[1], p01[0]}, d{p01[1], p23[0]};
        std::memcpy(ctx.st + even, &a, 16);
        std::memcpy(ctx.st + ((even + 2) & 7), &b, 16);
        std::memcpy(ctx.st + (even ^ 4), &c, 16);
        std::memcpy(ctx.st + ((even + 6) & 7), &d, 16);
    } else {
        std::memcpy(ctx.st + even, &z01, 16);
        std::memcpy(ctx.st + ((even + 2) & 7), &tail, 16);
        std::memcpy(ctx.st + (even ^ 4), &p01, 16);
        std::memcpy(ctx.st + ((even + 6) & 7), &p23, 16);
    }
    std::memcpy(xyzw20, &f01, 8);
    std::memcpy(xyzw20 + 2, &f23, 8);
    return true;
