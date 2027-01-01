"""Reuse the rounded projection at all x87 depths and store the final slots once."""
from hashlib import sha256

PIN = "b8109cbaf86b478a8ebf1b920bc8da6de6cb95392aa44d68587ab4277271c6c2"


def fused(prior, point):
    if sha256(prior.encode("ascii")).hexdigest() != PIN:
        raise ValueError("Check sphere25 inputs")
    # No guest stores between the previous argument pushes and the final
    # writeback. If the output aliases a plane, use the original order.
    # A single 56-byte bank contains the frame, center and radius.
    start = """    if (ctx.esp - 0x2699f0u + 55u > 30u &&
        (ctx.esp & 0x03ffffffu) <= 0x03ffffc8u &&
        ctx.esp + 43u - 0x25bb80u > 0x25bc63u - 0x25bb80u + 15u) [[likely]] {
"""
    # sphere20 is pinned by the caller. Do not commit partial x87
    # results if any output is exceptional. Fall through to the original
    # point transform and gate with the original post-push state.
    math = point[:point.index("    // Preserve even popped")]
    math = math.replace("return false;", "goto regular25;")
    gate = prior[prior.index("    float radius23;"):prior.index("    X86_MEMF32(0x2699f0u)")]
    gate = gate.replace("goto projected13;", "goto regular25;")
    for i, value in enumerate(("f01[0]", "f01[1]", "f23[0]")):
        gate = gate.replace(f"xyzw20[{i}]", value)
    gate = gate.replace("st6 = 0, st5 = 0", "st6 = p23[0], st5 = p01[1]")
    # The near rejection only replaces ST(7). On the other paths the
    # gate also replaces ST(5) and ST(6). Rotate pairs for odd TOP so
    # every store starts on an even slot, including the wrap at ST(7).
    finish = """    std::memcpy(frame + 28, &f01, 8);
    std::memcpy(frame + 36, &f23, 8);
    X86_MEMF32(0x2699f0u) = float(-z - radius);
    ctx.ecx = dst;
    ctx.edx = mat;
    const unsigned top = ctx.top & 7;
    const unsigned even = top & 6;
    if (top & 1) {
        const Pair20 a{st7, z01[0]}, b{z01[1], z23[0]};
        const Pair20 c{last20[1], p01[0]}, d{st5, st6};
        std::memcpy(ctx.st + even, &a, 16);
        std::memcpy(ctx.st + ((even + 2) & 7), &b, 16);
        std::memcpy(ctx.st + (even ^ 4), &c, 16);
        std::memcpy(ctx.st + ((even + 6) & 7), &d, 16);
    } else {
        const Pair20 b{z23[0], last20[1]}, c{p01[0], st5}, d{st6, st7};
        std::memcpy(ctx.st + even, &z01, 16);
        std::memcpy(ctx.st + ((even + 2) & 7), &b, 16);
        std::memcpy(ctx.st + (even ^ 4), &c, 16);
        std::memcpy(ctx.st + ((even + 6) & 7), &d, 16);
    }
    x87_compare(ctx, lhs, rhs);
    ctx.top = (top - depth) & 7;
    ctx.eax = (dst & 0xffff0000u) | (x87_status(ctx) & 0xff00u) | uint32_t(visible);
    ctx.top = top;
    ctx.esp += 48;
    return;
    }
regular25:
"""
    # Preserve the smaller constant-offset specialization for TOP=0.
    return (prior + "#ifndef THPS_REFERENCE_SPHERE25\n" +
            start + math + gate + finish + "#endif  // THPS_REFERENCE_SPHERE25\n")
