"""Share the exact bit-buffer refill prefix of the two 4928 readers."""
import hashlib

PINS = (
    ("0012CC27", "0012CC71", "0012CC7F", "68b845fdadaec99811d0febc1fada79760a4c36c258acfc5024cea3e7ef39743"),
    ("0012CD1A", "0012CD64", "0012CD72", "a1f79ae7e9abd88ea251d0007957d47d5698c4369aa12a0a7cc046d7bc6c244c"),
)
HELPER = """#ifndef THPS_REFERENCE_BITS21
// Leave the already buffered path inline. Only readers that need more
// bits enter this shared refill loop. The slow
// callback and return PCs belong to the callers. No flags escape the
// prefix. Keep the stack stores even when registers are restored.
static __attribute__((noinline)) bool Ready21(X86Context& ctx, uint8_t* base) {
    const uint32_t low = ctx.esp - 8u;
    const bool frame = (low & 0x03ffffffu) <= 0x04000000u - 8u;
    const auto stack = thps_va(low);
    auto word = [&](unsigned i) -> x86_u32u& {
        const auto a = frame ? stack + i : thps_va(low + i);
        return *reinterpret_cast<x86_u32u*>(base + a);
    };
    const uint32_t src = ctx.esi + 24u;
    const bool linear = (src & 0x03ffffffu) <= 0x04000000u - 16u;
    const auto start = thps_va(src);
    auto field = [&](unsigned i) -> x86_u32u& {
        const auto a = linear ? start + i : thps_va(src + i);
        return *reinterpret_cast<x86_u32u*>(base + a);
    };
    auto& bits = field(12);
    word(4) = ctx.ebx;
    word(0) = ctx.edi;
    auto& cursor = field(0);
    auto& left = field(4);
    auto& buffer = field(8);
    for (;;) {
        ctx.edx = left;
        if (int32_t(ctx.edx) <= 0) break;
        // The input byte itself may alias the word being shifted.
        buffer <<= 8;
        const uint32_t pos = cursor;
        const uint32_t value = X86_MEM8(pos);
        bits += 8;
        buffer |= value;
        cursor = ctx.ecx = pos + 1;
        left = --ctx.edx;
        if (bits > 24) break;
        X86_BARRIER();
    }
    ctx.edi = word(0);
    ctx.ebx = word(4);
    return bits > 24 || int32_t(left) > 0;
}
#endif
"""


def overlay(text):
    for pc, cut, jump, pin in PINS:
        entry = "X86_FUNC(__imp__sub_" + pc + ")"
        a = text.index(entry)
        b = text.index("X86_WEAK_FUNC(sub_" + pc + ",", a)
        fn = text[a:b]
        first = fn.index("\t// " + ("0012CC36" if pc == "0012CC27" else "0012CD29"))
        last = fn.index("\t// " + cut)
        prefix = fn[first:last]
        guard = "#ifdef THPS_REFERENCE_BITS21\n"
        tail = "#else\n\tif (Ready21(ctx, base)) goto loc_" + jump + ";\n#endif\n"
        if guard in fn:
            if fn.count(guard) != 1 or fn.count(tail) != 1 or (guard + prefix) not in fn:
                raise ValueError("Changed reader guard")
            fn = fn.replace(guard, "").replace(tail, "")
        if hashlib.sha256(fn.encode("ascii")).hexdigest() != pin:
            raise ValueError("Unexpected reader body " + pc)
        first = fn.index("\t// " + ("0012CC36" if pc == "0012CC27" else "0012CD29"))
        last = fn.index("\t// " + cut)
        text = text[:a] + fn[:first] + guard + fn[first:last] + tail + fn[last:] + text[b:]
    first = "X86_FUNC(__imp__sub_" + PINS[0][0] + ")"
    if HELPER not in text:
        if "static __attribute__((noinline)) bool Ready21(" in text:
            raise ValueError("Changed reader helper")
        text = text.replace(first, HELPER + first)
    return text
