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
    result = edit(raw, body, HEAD + body + MID + fast + TAIL)
    if text != raw and text != result:
        raise ValueError("Modified traversal overlay")
    return result
