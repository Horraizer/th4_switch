"""Translate stable 64 MiB banks once in the 376F0 colour scatter."""
from hashlib import sha256

PIN = "62b4818af51f401f63a679dddab4b210be6d0782d6cb9f997dfcf11d757425e1"
FAST = """#ifndef THPS_REFERENCE_MATERIAL23
    // Signed byte idx selects [edi-516, edi+507] including all four bytes.
    // A table crossing a bank keeps the original loop. No host pointer
    // is formed for an unused table. The scatter can alias its own input.
    if (((ctx.edi - 516u) & 0x03ffffffu) <= 0x03fffc00u) [[likely]] {
        const uint32_t obj = ctx.esi;
        const uint32_t table = thps_va(ctx.edi - 4u);
        uint32_t i = ctx.eax, dst = ctx.ecx;
        uint32_t src = X86_MEM32(obj + 132u) + i;
        for (;;) {
            const uint32_t in = src, out = dst;
            const uint32_t a = thps_va(in) ^ in, b = thps_va(out) ^ out;
            do {
                const int8_t idx = int8_t(base[src ^ a]);
                if (idx) {
                    uint32_t colour;
                    std::memcpy(&colour, base + (table + uint32_t(idx) * 4u), 4);
                    std::memcpy(base + (dst ^ b), &colour, 4);
                }
                dst += X86_MEM16(obj + 6u);
                const uint32_t count = X86_MEM16(obj + 8u);
                if (++i >= count) {
                    ctx.eax = i;
                    ctx.ecx = dst;
                    ctx.edx = count;
                    goto loc_00037747;
                }
                X86_BARRIER();
                src = X86_MEM32(obj + 132u) + i;
            } while ((((src ^ in) | (dst ^ out)) >> 26) == 0);
        }
    }
#endif
"""


def local(block):
    if sha256(block.encode("ascii")).hexdigest() != PIN:
        raise ValueError("Changed 376F0 local loop")
    return FAST + block
