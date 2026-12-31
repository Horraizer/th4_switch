"""Share the frame translations in the material state dispatcher."""
from hashlib import sha256
import scene17
import re

NAME = "__imp__sub_0003B640"
START = "X86_FUNC(" + NAME + ")"
STOP = "X86_WEAK_FUNC(sub_0003B640,"
PIN = "67f21dab332112e95ef69adafee9cce442992acaf5f7fffada62d86596635487"
TAG = "THPS_REFERENCE_GEOMETRY14"
HEAD = "#ifdef " + TAG + "\n"
MID = "#else  // " + TAG + "\n"
TAIL = "#endif  // " + TAG + "\n"
FRAME = """    const uint32_t low14 = ctx.esp - 8u;
    uint32_t di14 = low14, si14 = low14 + 4u;
    uint32_t key14 = low14 + 12u, value14 = low14 + 16u;
    if ((low14 & 0x7fffffffu) > 0x07ffffecu) [[unlikely]] {
        di14 = thps_va(di14);
        si14 = thps_va(si14);
        key14 = thps_va(key14);
        value14 = thps_va(value14);
    }
"""


FRAME = scene17.overlay(FRAME, 1)


def original(text):
    if TAG not in text:
        return text
    if any(text.count(k) != 1 for k in (HEAD, MID, TAIL)):
        raise ValueError("Broken geometry14 markers")
    left, rest = text.split(HEAD)
    ref, rest = rest.split(MID)
    _, right = rest.split(TAIL)
    return left + ref + right


def body(text):
    if text.count(START) != 1 or text.count(STOP) != 1:
        raise ValueError("Unexpected state entry")
    i = text.index(START)
    return text[i:text.index(STOP, i)]


def fast(old):
    # Lower addresses only. Preserve the actual load/store order even
    # when the stack overlaps a jump table or a cached state word.
    def word(addr):
        return "(*reinterpret_cast<x86_u32u*>(base + " + addr + "))"

    lines = old.splitlines(True)
    lines.insert(1, FRAME)
    for i, line in enumerate(lines):
        m = re.match(r"\t// 0003B([0-9A-F]{3}) ", line)
        if not m:
            continue
        pc = int(m[1], 16)
        stmt = lines[i+1]
        if pc in (0x657, 0x658):
            addr = "si14" if pc == 0x657 else "di14"
            stmt = stmt.replace("X86_PUSH32(v);", "ctx.esp -= 4; " + word(addr) + " = v;")
        elif pc in (0x640, 0x660, 0x67e, 0x6de, 0x741, 0x7e0, 0x8cb, 0x909):
            addr = "key14" if pc == 0x640 else "value14"
            stmt = re.sub(r"uint32_t ea = .*?; ", "", stmt)
            stmt = stmt.replace("X86_MEM32(ea)", word(addr))
        elif pc in (0x8fd, 0x904, 0x93b, 0x94d, 0x960, 0x961):
            # These restores are reachable only without a guest call.
            addr = "di14" if pc in (0x8fd, 0x93b, 0x960) else "si14"
            stmt = stmt.replace("X86_MEM32(ctx.esp)", word(addr))
        elif pc in (0x7e7, 0x8cf, 0x8e9, 0x8fe, 0x90d, 0x93c, 0x946, 0x94f, 0x959):
            # Key 1..35, with unsigned offsets -4/-8/-32 and stride
            # 4 or 128. All resulting EAs stay in the low direct bank.
            stmt = stmt.replace("X86_MEM32(ea)", word("ea"))
        lines[i+1] = stmt
    return "".join(lines)


def overlay(text, edit):
    text = scene17.overlay(text)
    raw = original(text)
    old = body(raw)
    if sha256(old.encode("ascii")).hexdigest() != PIN:
        raise ValueError("Changed state dispatcher")
    out = edit(raw, old, HEAD + old + MID + fast(old) + TAIL)
    if text != raw and text != out:
        raise ValueError("Modified geometry14 overlay")
    return out
