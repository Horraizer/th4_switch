"""Guard direct stack and node accesses at the four sphere gates in unit 17."""
from hashlib import sha256
import scene17

ENTRY = "X86_FUNC(__imp__sub_0003CF20)"
END = "X86_WEAK_FUNC(sub_0003CF20,"
PIN = "c3596f457ccc04db74001422388538e3b5d31052d3d371b064df7b6f97f6b9a1"
HEAD = '#ifdef THPS_REFERENCE_TRAVERSE\n'
MID = "#else  // THPS_REFERENCE_TRAVERSE\n"
TAIL = "#endif  // THPS_REFERENCE_TRAVERSE\n"
SITES = (0x3CF7B, 0x3D196, 0x3D23E, 0x3D33A)


def original(text):
    if "THPS_REFERENCE_TRAVERSE" not in text:
        return text
    if any(text.count(k) != 1 for k in (HEAD, MID, TAIL)):
        raise ValueError("Malformed traversal overlay")
    a, rest = text.split(HEAD)
    before, rest = rest.split(MID)
    _, b = rest.split(TAIL)
    return a + before + b


def overlay(text, edit):
    text = scene17.overlay(text)
    raw = original(text)
    if raw.count(ENTRY) != 1 or raw.count(END) != 1:
        raise ValueError("Unexpected traversal entry")
    start = raw.index(ENTRY)
    body = raw[start:raw.index(END, start)]
    if sha256(body.encode("ascii")).hexdigest() != PIN:
        raise ValueError("Unexpected traversal translation")
    fast = body
    for pc in SITES:
        at = fast.index(f"\t// {pc:08X} ")
        end = fast.index("\n", fast.index("sub_0003C290(ctx, base);", at)) + 1
        block = fast[at:end]
        if [block.count(k) for k in ("X86_MEM8(", "X86_MEM32(", "X86_PUSH32(")] != [2, 3, 3]:
            raise ValueError("Unexpected gate operands")
        plain = block.replace("X86_MEM8(ea)", "base[ea]").replace(
            "X86_MEM32(ea)", "(*reinterpret_cast<x86_u32u*>(base + ea))")
        plain = plain.replace("X86_PUSH32(", "push11(")
        # Each masked start is <= the masked OR. The
        # accepted windows avoid both mirrors, including for D-stack frames.
        # The stack touches 64 bytes from ESP-12, the node at most 116.
        # The guard expires at the first call. Keep every guest load.
        guard = """    if ((((ctx.esp - 12u) | ctx.esi) & 0x7fffffffu) <= 0x07ffff8cu) [[likely]] {
        auto push11 = [&](uint32_t v) {
            ctx.esp -= 4;
            std::memcpy(base + ctx.esp, &v, 4);
        };
"""
        guard = scene17.overlay(guard, 1)
        fast = edit(fast, block, guard + plain + "    } else {\n" + block + "    }\n")
    # The two hot loops arrive from signed index/count compares. On
    # entry cb is zero. On a back edge it is the captured end index.
    # Limit each look-ahead to this list and the same mapped page.
    # Never consume a prediction as guest state: calls can change the
    # list itself, a pointer, or any of the pointed-to flags.
    previous = fast
    # CFF8 already loads the same private stack word into EAX.
    # INC, CMP and JL leave EAX intact, without stores or callbacks.
    # Only the loop entry needs the CF71 load. Keep the back-edge barrier.
    fast = edit(fast, "loc_0003CF71:\n", "")
    fast = edit(fast, "\t// 0003CF75 ", "loc_0003CF71:\n\t// 0003CF75 ")
    # Each mirror has either bit 27 (bank 2) or bit 29 (bank 60).
    # Test the final effective address, not the guest object pointer.
    for pc in ("CF75", "CF78", "CFF8", "CFFC", "D190", "D193", "D207"):
        i = fast.index("\n", fast.index("\t// 0003" + pc + " ")) + 1
        end = fast.index("\n", i)
        read = edit(fast[i:end], "X86_MEM32(ea)",
                    "(*reinterpret_cast<x86_u32u*>(base + "
                    "(__builtin_expect(!(ea & 0x28000000u), 1) ? ea : thps_va(ea))))")
        fast = fast[:i] + read + fast[end:]
    for pc, reg in (("0003CF78", "ebx"), ("0003D193", "ebp")):
        start = fast.index(f"\t// {pc} mov esi, [ecx+{reg}*4]")
        saved = fast.index("        auto push11", start)
        fast = fast[:saved] + "        const uint32_t end20 = cb;\n" + fast[saved:]
        pos = fast.index("\t// 0003CF8B " if reg == "ebx" else "\t// 0003D1A6 ", saved)
        hint = """#if defined(__GNUC__) && !defined(THPS_REFERENCE_HINT20)
    {
        const uint32_t index20 = ctx.REG;
        const uint32_t slot20 = ctx.ecx + 4u * index20;
        if (end20 >= 512u && (index20 & 3u) == 1u && index20 < 0x7ffffff9u &&
            index20 + 6u < end20 && (slot20 & 4095u) <= 4096u - 28u) {
            uint32_t next20[4];
            std::memcpy(next20, base + thps_va(slot20) + 12u, sizeof(next20));
            const auto addr20 = reinterpret_cast<uintptr_t>(base);
            if (!((next20[0] | next20[1] | next20[2] | next20[3]) & 0x28000000u)) {
#pragma GCC unroll 4
                for (auto node : next20) {
                    __builtin_prefetch(reinterpret_cast<const void*>(addr20 + node + 16u), 0, 3);
                    __builtin_prefetch(reinterpret_cast<const void*>(addr20 + node + 108u), 0, 3);
                }
            }
        }
    }
#endif
""".replace("ctx.REG", "ctx." + reg)
        fast = fast[:pos] + hint + fast[pos:]
    result = edit(raw, body, HEAD + body + MID + fast + TAIL)
    if text not in (raw, result, edit(raw, body, HEAD + body + MID + previous + TAIL)):
        raise ValueError("Modified traversal overlay")
    return result
