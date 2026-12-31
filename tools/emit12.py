"""Translate the stack and 96-byte particle quad windows once per emission."""
from hashlib import sha256
import re

START = "\t// 000457C0 "
STOP = "\t// 00045A42 "
PIN = "3b2869055a1e2e4fdfc880a40c1a0633c5ed08ca95b64b38ce0e2fee9447a84d"
BEGIN = "#ifdef THPS_REFERENCE_EMIT\n"
MID = "#else  // THPS_REFERENCE_EMIT\n"
END = "#endif  // THPS_REFERENCE_EMIT\n"
GROUP = re.compile(BEGIN + "(.*?)" + MID + ".*?" + END, re.S)


def original(text):
    return GROUP.sub(lambda m: m[1], text)


def span(text):
    i = text.index(START)
    return text[i:text.index(STOP, i)]


def guarded(block):
    # The pinned straight-line block writes four 24-byte vertices and
    # accesses the stack up to ESP+0x107. ESI advances as vertices are
    # written. Keep the same writes, alias order, flags and x87 operations.
    types = {"8": "uint8_t", "16": "x86_u16u", "32": "x86_u32u", "F32": "x86_f32u"}
    lines = []
    for line in block.splitlines(True):
        if "X86_MEM" in line:
            reg = re.search(r"ea = \(uint32_t\)\(ctx\.(esp|esi)", line)[1]
            ptr = "stack12 + (ea - ctx.esp)" if reg == "esp" else "quad12 + (ea - start12)"
            line = re.sub(r"X86_MEM(\w+)\(ea\)", lambda m:
                          "(*reinterpret_cast<" + types[m[1]] + "*>(" + ptr + "))", line)
        lines.append(line)
    fast = "".join(lines)
    if "X86_MEM" in fast or fast.count("reinterpret_cast<") != 113:
        raise ValueError("Unexpected quad operands")
    return """    if ((ctx.esp & 0x03ffffffu) <= 0x03fffef8u &&
        (ctx.esi & 0x03ffffffu) <= 0x03ffffa0u) [[likely]] {
        const auto start12 = ctx.esi;
        auto* stack12 = base + thps_va(ctx.esp);
        auto* quad12 = base + thps_va(start12);
""" + fast + "    } else {\n" + block + "    }\n"


def overlay(text, edit):
    raw = original(text)
    block = span(raw)
    if ("THPS_REFERENCE_EMIT" in raw or raw.count(START) != 4 or raw.count(block) != 4 or
            sha256(block.encode("ascii")).hexdigest() != PIN):
        raise ValueError("Unexpected 4928 particle emission")
    result = edit(raw, block, BEGIN + block + MID + guarded(block) + END)
    if text != raw and text != result:
        raise ValueError("Modified particle overlay")
    return result
