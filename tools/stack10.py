"""Group contiguous guest stack accesses in the hot 4928 draw routines."""
import re

# First instruction and number of words. Positive counts include a
# direct call's return address. Negative counts are register restores.
SITES = {
    14: {
        0x36CE0: {0x36E62: -3},
        0x36E70: {0x36E90: 3, 0x36EA8: 3, 0x36F16: 4, 0x36F48: 3,
                  0x37050: 4, 0x37063: -3, 0x3706A: 4},
        0x376F0: {0x37705: 4},
        0x37790: {0x377A1: 4},
        0x378BA: {0x378BA: 4, 0x378CD: 4, 0x37903: -4},
    },
    16: {
        0x3B280: {0x3B295: 3, 0x3B2A4: 3},
        0x3B5F0: {0x3B621: 4},
    },
}
HEADER = '#include "stack10.h"' + "\n"
GROUP = re.compile(r"#ifdef THPS_REFERENCE_STACK\n(.*?)#else\n(.*?)#endif  // THPS_REFERENCE_STACK\n", re.S)
REG = r"ctx\.e(?:[abcd]x|[sd]i|bp)"
PUSH = re.compile(r"\t\{ uint32_t v = \(uint32_t\)\((" + REG + r"|0x[0-9A-F]+u)\); X86_PUSH32\(v\); \}")
CALL = re.compile(r"\tX86_PUSH32\((0x[0-9A-F]+u)\); (sub_[0-9A-F]{8}\(ctx, base\);)")
POP = re.compile(r"\t\{ uint32_t v = X86_MEM32\(ctx\.esp\); ctx\.esp \+= 4; (" + REG + r") = \(uint32_t\)\(v\); \}")


def original(text):
    return GROUP.sub(lambda m: m[1], text.replace(HEADER, ""))


def convert(block, count):
    # Match the actual emitted statements. Labels, hooks, memory operands,
    # ESP as a source/destination and indirect calls break the group.
    lines = block.splitlines()
    for comment in lines[::2]:
        if not re.fullmatch(r"\t// [0-9A-F]{8} (push|call|pop) .+", comment):
            raise ValueError("Unexpected instruction in stack group")
    statements = lines[1::2]
    if count < 0:
        loads = [POP.fullmatch(line) for line in statements]
        if not all(loads):
            raise ValueError("Expected plain register restores")
        out = ["\t{", f"\t\tauto words = thps::stack::Pop<{-count}>(ctx, base);"]
        out += [f"\t\t{m[1]} = words.data[{i}];" for i, m in enumerate(loads)]
        return "\n".join(out + ["\t}", ""])
    pushes = [PUSH.fullmatch(line) for line in statements[:-1]]
    call = CALL.fullmatch(statements[-1])
    if not call or not all(pushes):
        raise ValueError("Expected plain arguments and a direct call")
    args = ", ".join([call[1]] + [m[1] for m in reversed(pushes)])
    return f"\tthps::stack::Push<{count}>(ctx, base, {args});\n\t{call[2]}\n"


def overlay(unit, text):
    text = original(text)
    if "THPS_REFERENCE_STACK" in text or not text.startswith('#include "x86_recomp_shared.h"\n'):
        raise ValueError("Unexpected guest unit")
    # Shared guest tails can also appear under another entry point.
    for entry, sites in SITES[unit].items():
        begin = text.index(f"X86_FUNC(__imp__sub_{entry:08X})")
        end = text.index(f"X86_WEAK_FUNC(sub_{entry:08X},", begin)
        text = text[:begin] + function(text[begin:end], sites) + text[end:]
    return HEADER + text


def function(text, sites):
    for address, count in sites.items():
        marker = f"\t// {address:08X} "
        if text.count(marker) != 1:
            raise ValueError(f"Unexpected stack site {address:08X}")
        start = text.index(marker)
        end = start
        for _ in range(2 * abs(count)):
            end = text.index("\n", end) + 1
        block = text[start:end]
        fast = convert(block, count)
        text = (text[:start] + "#ifdef THPS_REFERENCE_STACK\n" + block +
                "#else\n" + fast + "#endif  // THPS_REFERENCE_STACK\n" + text[end:])
    return text
