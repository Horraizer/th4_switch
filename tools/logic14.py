"""Reuse the immediately preceding packed rotation key on scan advance."""
from hashlib import sha256

PINS = {
    "525D0": "4bb432d517f9dc0896acfceb65f22117aa50db01570ad8882cdeb94ce9f33142",
    "53620": "f47aed9cfe0db4cb6336bb2bc85feaa48217003b85ce28bbf75a2b8a56889044",
    "53678": "7fd1d875cd96c81ad12f6f5cae85341dc87ccfe37f12fe1b376ea3e1fb30cda8",
}
HEAD = "#ifdef THPS_REFERENCE_LOGIC14\n"
MID = "#else  // THPS_REFERENCE_LOGIC14\n"
TAIL = "#endif  // THPS_REFERENCE_LOGIC14\n"

# The first decode already saved the same ESI and EDI below the call.
# Only arguments and return address change there. Keep all three pushes.
# At call entry ESP-8 .. ESP+91 covers both saves, scratch and both keys.
# Restrict reuse to the D-stack (runtime/kernel/memory.h). Neither of
# the mirrored banks maps there. Keys read at most eight bytes, and
# their indexed lookup table is in the low image. Reject split inputs.
REUSE = """    {
        const uint32_t s = ctx.esp - 8u;
        if (s - 0xd0000000u <= 0x10000000u - 100u &&
            ctx.esi - (0xd0000000u - 7u) >= 0x10000000u + 7u &&
            (ctx.esi & 0x03ffffffu) <= 0x04000000u - 8u) {
            std::memcpy(base + s + 76u, base + s + 92u, 8);
            ctx.eax = next14;
            ctx.ecx = cx14;
            ctx.edx = dx14;
            ctx.esp += 4;
        } else {
            sub_000525D0(ctx, base);
        }
    }
"""


def body(text, addr):
    begin = f"X86_FUNC(__imp__sub_000{addr})"
    end = f"X86_WEAK_FUNC(sub_000{addr},"
    if text.count(begin) != 1 or text.count(end) != 1:
        raise ValueError("Unexpected logic entry " + addr)
    i = text.index(begin)
    return text[i:text.index(end, i)]


def original(text):
    if "THPS_REFERENCE_LOGIC14" not in text:
        return text
    if any(text.count(tag) != 1 for tag in (HEAD, MID, TAIL)):
        raise ValueError("Malformed logic overlay")
    a, rest = text.split(HEAD)
    old, rest = rest.split(MID)
    _, b = rest.split(TAIL)
    return a + old + b


def overlay(text, edit):
    raw = original(text)
    for addr, pin in PINS.items():
        if sha256(body(raw, addr).encode("ascii")).hexdigest() != pin:
            raise ValueError("Unexpected logic translation " + addr)
    start = raw.index(body(raw, "53620"))
    last = body(raw, "53678")
    old = raw[start:raw.index(last) + len(last)]
    fast = old
    for addr in ("53620", "53678"):
        src = body(raw, addr)
        decl = "\tX86_LOAD_FLAGS();\n"
        dst = edit(src, decl, decl + "    uint32_t next14, cx14, dx14;\n")
        for pc, replacement in (
            ("536AE", "    next14 = ctx.eax; cx14 = ctx.ecx; dx14 = ctx.edx;\n"),
            ("53702", REUSE),
        ):
            pos = dst.index("\t// 000" + pc + " ")
            line = dst[pos:].splitlines(True)[1]
            if pc == "536AE":
                replacement = line + replacement
            else:
                replacement = line[:line.index("sub_000525D0(")].rstrip() + "\n" + replacement
            dst = edit(dst, line, replacement)
        fast = edit(fast, src, dst)
    result = edit(raw, old, HEAD + old + MID + fast + TAIL)
    if text != raw and text != result:
        raise ValueError("Modified logic overlay")
    return result
