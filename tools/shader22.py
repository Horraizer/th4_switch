"""Use a linear guest stack for the two unit 16 shader binds."""
from hashlib import sha256


PINS = {
    "C0": "922d5f4033484b1598071e710095f877f50edd2b966a7b53cfff35a44469c143",
    "F0": "3b1b9cb81b6177f922c872d0faf9175c98614ab521f3fe157c2fc0ef13f13047",
}

# On kernel stacks all bytes from esp-16 through esp+7 map linearly
# (including both adjacent banks), disjoint from these globals. Keep
# every stack store. The no-call returns leave ESI and EBX unchanged.
# Calls rejoin the actual translation with the full guest frame built.
# In particular never assume a callback preserves registers or ESP.
C0 = """\
    if ((ctx.esp >> 28) == 0xdu) [[likely]] {
        auto* sp = base + ctx.esp;
        ctx.eax = X86_MEM32(0x25BCBCu);
        std::memcpy(sp - 4, &ctx.esi, 4);
        uint32_t arg;
        std::memcpy(&arg, sp + 4, 4);
        if (arg != ctx.eax) {
            ctx.esi = arg;
            const uint32_t ret = 0x3B5DDu;
            std::memcpy(sp - 8, &arg, 4);
            std::memcpy(sp - 12, &ret, 4);
            ctx.esp -= 12;
            goto bind22_c;
        }
        ctx.esp += 4;
        return;
    }
"""
F0 = """\
    if ((ctx.esp >> 28) == 0xdu) [[likely]] {
        auto* sp = base + ctx.esp;
        ctx.eax = X86_MEM32(0x25BCC0u);
        std::memcpy(sp - 4, &ctx.ebx, 4);
        std::memcpy(sp - 8, &ctx.esi, 4);
        if (!ctx.eax) {
            uint32_t arg;
            std::memcpy(&arg, sp + 4, 4);
            if (arg != X86_MEM32(0x25BCC4u)) {
                ctx.ebx = 0;
                ctx.esi = arg;
                const uint32_t ret = 0x3B60Fu;
                std::memcpy(sp - 12, &arg, 4);
                std::memcpy(sp - 16, &ret, 4);
                ctx.esp -= 16;
                goto bind22_f;
            }
            if (X86_MEM8(0x25BD08u) && arg) {
                ctx.ebx = 0;
                ctx.esi = arg;
                ctx.esp -= 8;
                goto bind22_constants;
            }
        }
        X86_MEM8(0x25BD08u) = 0;
        ctx.esp += 4;
        return;
    }
"""


def body(text, key):
    start = f"X86_FUNC(__imp__sub_0003B5{key}) {{"
    end = f"X86_WEAK_FUNC(sub_0003B5{key}, __imp__sub_0003B5{key})"
    if text.count(start) != 1 or text.count(end) != 1:
        raise ValueError("Unexpected bind entry " + key)
    return text[text.index(start):text.index(end, text.index(start)) + len(end)]


def overlay(text, *, restore=False):
    for key, prefix, call in (("C0", C0, "00117F80"), ("F0", F0, "00119140")):
        src = body(text, key)
        pc = "C9" if key == "C0" else "F0"
        inserts = [
            (f"\t// 0003B5{pc} mov eax,", "#ifndef THPS_REFERENCE_SHADER22\n" +
             prefix + "#endif\n"),
            (" sub_" + call + "(ctx, base);", "\nbind22_" + key[0].lower() + ":\n\t"),
        ]
        if key == "F0":
            inserts.append(("#ifdef THPS_REFERENCE_STACK\n", "bind22_constants:\n"))
        raw = src
        for anchor, addition in inserts:
            raw = raw.replace(addition + anchor, anchor)
        if sha256(raw.encode("ascii")).hexdigest() != PINS[key]:
            raise ValueError("Changed bind translation " + key)
        out = raw
        for anchor, addition in inserts:
            if out.count(anchor) != 1:
                raise ValueError("Unexpected bind site " + key)
            out = out.replace(anchor, addition + anchor)
        if src not in (raw, out):
            raise ValueError("Incomplete bind overlay " + key)
        text = text.replace(src, raw if restore else out)
    return text
