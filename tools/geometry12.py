"""Keep call-free loop registers local and guard contiguous material accesses."""
from hashlib import sha256
import scene17
import material23
import re

PINS = {
    "36E70": "517c3b6a6ff00767e5e178b190252014b40a8c5720391d8b0b49656a3a6f8ed7",
    "376F0": "1e96c70596e9e42e678d826453715abd38f46967aea1c0219d59704c79c49d1a",
    "377B5": "c5987b2ab1a248c8f5eb8d8c1efc5d9d0c2f02c3160064cb16b9a279dd82d8fd",
}
TAG = "THPS_REFERENCE_GEOMETRY12"
OPEN = "#ifdef " + TAG + "\n"
MID = "#else  // " + TAG + "\n"
END = "#endif  // " + TAG + "\n"
GROUP = re.compile(OPEN + "(.*?)" + MID + ".*?" + END, re.S)


def original(text):
    return GROUP.sub(lambda m: m[1], text)


def body(text, pc):
    start = f"X86_FUNC(__imp__sub_000{pc})"
    stop = f"X86_WEAK_FUNC(sub_000{pc},"
    if text.count(start) != 1 or text.count(stop) != 1:
        raise ValueError(pc)
    i = text.index(start)
    return text[i:text.index(stop, i)]


def local(block):
    # Both backedges stay inside the block. No guest call or other exit.
    # Keep memory reads, stores, barriers and all generated flag arithmetic.
    regs = sorted(set(re.findall(r"ctx\.(e\w+)", block)))
    out = ["\t{"] + [f"\tuint32_t g_{r} = ctx.{r};" for r in regs]
    out.append(block.replace("ctx.", "g_").rstrip())
    out.extend(f"\tctx.{r} = g_{r};" for r in regs)
    return "\n".join(out + ["\t}", ""])


def direct(block, stack):
    # A 12-byte window at either start must fit within a direct address range.
    addr = "(ctx.esp + 16u)" if stack else "((ctx.eax - 4u) | ctx.ebx)"
    lines = block.splitlines(True)
    for i, line in enumerate(lines):
        if not stack or "(ctx.esp +" in line:
            lines[i] = line.replace("X86_MEM32(ea)", "(*reinterpret_cast<x86_u32u*>(base + ea))")
    return (f"\tif (({addr} & 0x7fffffffu) <= 0x07fffff4u) [[likely]] {{\n"
            + "".join(lines) + "\t} else {\n" + block + "\t}\n")


def overlay(text, edit):
    text = scene17.overlay(text)
    raw = original(text)
    if TAG in raw:
        raise ValueError("Broken geometry markers")
    result = raw
    for pc, pin in PINS.items():
        old = body(raw, pc)
        if sha256(old.encode("ascii")).hexdigest() != pin:
            raise ValueError("Changed geometry " + pc)
        new = old
        sites = {"36E70": [("36FD0", "36FE0"), ("37010", "3703F"), ("37078", "37088")],
                 "376F0": [("37724", "37747")], "377B5": [("377E2", "37810")]}
        for a, b in sites[pc]:
            key = "\t// 000" if pc == "36E70" else "loc_000"
            suffix = " " if pc == "36E70" else ":"
            i = old.index(key + a + suffix)
            block = old[i:old.index(key + b + suffix, i + 1)]
            if not block or new.count(block) != 1:
                raise ValueError(a)
            fast = direct(block, a == "37010") if pc == "36E70" else local(block)
            if a == "37724":
                fast = material23.local(fast)
            if pc == '36E70':
                fast = scene17.overlay(fast, 1)
            new = edit(new, block, OPEN + block + MID + fast + END)
        result = edit(result, old, new)
    if text not in (raw, result, result.replace(material23.FAST, "")):
        raise ValueError("Modified geometry overlay")
    return result
