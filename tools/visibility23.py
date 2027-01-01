"""Specialize the normal untransformed occluder query on a kernel stack."""
from hashlib import sha256

START = "X86_FUNC(__imp__sub_0003A350)"
END = "X86_WEAK_FUNC(sub_0003A350,"
PIN = "ce0ebe5b1a88b9ba14aaacb406876c2c152db93c6a3bb66fde9876fbf86d9a3b"
MATH = "4d623df0944a5df5f19b180d0b80a8f3291e0221546f665070e900587b31e31c"
ANCHOR = "\t// 0003A350 mov eax,"
HOOK = '#include "visibility23.inc"\n'
PREFIX = """#ifndef THPS_REFERENCE_VISIBILITY23
// With no extra matrix, the point copy and saved registers are the
// only guest writes before the result. D-stack frames cannot overlap
// the global table. Reject a point alias, a split bank or an unusual
// operand before committing state, so the original path can restart.
if ((ctx.esp >> 28) == 13 && (ctx.fcw & 0x300) && ctx.top < 8 &&
        !X86_MEM32(0x2699e8u)) {
    const uint32_t count = X86_MEM32(0x25bd9cu);
    if (!count || count > 64) goto slow23;
    auto* frame = base + (ctx.esp - 32u);
    uint32_t point;
    std::memcpy(&point, frame + 36, 4);
    if ((point & 0x03ffffffu) > 0x03fffff4u ||
            point - (ctx.esp - 44u) < 60u) goto slow23;
    float xyz[3], radius;
    std::memcpy(xyz, base + thps_va(point), 12);
    std::memcpy(&radius, frame + 40, 4);
    const float signed_radius = -radius;
    const double x = xyz[0], y = xyz[1], z = xyz[2], limit = signed_radius;
    if (!std::isfinite(limit)) goto slow23;
    const uint8_t* table = base + 0x25bda4;
"""
SUFFIX = """            const uint32_t regs[] = {ctx.edi, ctx.esi, ctx.ebx};
            std::memcpy(frame, regs, 12);
            std::memcpy(frame+12, &signed_radius, 4);
            std::memcpy(frame+16, xyz, 12);
            X87_ST(7) = d;
            X87_ST(6) = yy;
            x87_compare(ctx, d, limit);
            ctx.eax = (point & 0xffff0000u) | x87_status(ctx);
            ctx.ecx = 0x25bda8u + 92*i + 16*j;
            ctx.edx = j;
            if (inside) {
                // Rejoin the guest's counter write and pops. The write
                // can alias the saved EBX if the counter index wraps.
                ctx.esp -= 32;
                ctx.esi = i;
                ctx.ebx = count;
                goto thps_occ_hit;
            }
            ctx.eax &= 0xffffff00u;
            ctx.esp += 4;
            return;
        }
    }
}
slow23:
#endif
"""


def helper(math):
    if sha256(math.encode("ascii")).hexdigest() != MATH:
        raise ValueError("Recheck plane arithmetic")
    loop = math[math.index("    for (uint32_t i = 0;"):math.index("            X87_ST(7)")]
    loop = loop.replace("ctx.ebx", "count").replace("loc_0003A3A4", "slow23")
    return PREFIX + loop + SUFFIX


def overlay(full):
    a = full.index(START)
    old = full[a:full.index(END, a)]
    plain = old.replace(HOOK, "")
    if sha256(plain.encode("ascii")).hexdigest() != PIN:
        raise ValueError("Recheck occluder entry")
    result = plain.replace(ANCHOR, HOOK + ANCHOR)
    if old not in (plain, result):
        raise ValueError("Partial occluder overlay")
    return full.replace(old, result)
