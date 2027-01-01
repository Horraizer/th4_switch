"""Rebase the matrix transfers in unit 14. Share the three identical tails."""
from hashlib import sha256
import re

ENTRY = "X86_FUNC(__imp__sub_00036172)"
LOOP = "2f9dd934127b9a585e582bf032bd2c9607c69beb10198b01cf500430d619a035"
TAIL = "3eea0379f9764286625f04a9fa63829ee2a65d1986a91d1c8e6638c1784cea8f"
START = "// begin ge21\n"
END = "// end ge21\n"
REF = "#endif\n    {\n"
CALL = "\tMatrixTail21(ctx, base);\n"
HELPER = "[[gnu::noinline]] static void MatrixTail21(X86Context& ctx, uint8_t* base) {\n"


def original(text):
    if START not in text:
        return text
    groups = re.findall(re.escape(START) + "(.*?)" + re.escape(END), text, re.S)
    if len(groups) != 2 or not groups[0].startswith(HELPER):
        raise ValueError("Invalid ge21 markers")
    for i, item in enumerate(groups):
        if item.count(REF) != 1:
            raise ValueError("Missing ge21 reference")
        raw = item.split(REF)[1].split("    }\n")[0]
        text = text.replace(START + item + END, raw if i else "")
        if not i:
            text = text.replace(CALL, raw)
    return text


def site(text, a, b, digest, count):
    start = text.index("\t// 000" + a + " ")
    block = text[start:text.index("\t// 000" + b + " ", start)]
    if text.count(block) != count or sha256(block.encode("ascii")).hexdigest() != digest:
        raise ValueError("Changed matrix block " + a)
    return block


def rebase(block, loop):
    # Offset differences are unsigned. Both guest intervals must fit in
    # their own translation bank. No restrict or bulk transpose: stores
    # can change the next word loaded, including through guest mirrors.
    read = r"(ctx\.e\w+) = \(uint32_t\)\(X86_MEM32\(ea\)\);"
    write = r"X86_MEM32\(ea\) = \(uint32_t\)\((ctx\.e\w+)\);"
    code, n = re.subn(read, r"std::memcpy(&\1, in21 + (ea - src21), 4);", block)
    code, m = re.subn(write, r"std::memcpy(out21 + (ea - dst21), &\1, 4);", code)
    if n != 12-int(loop) or m != 12 or "X86_MEM" in code:
        raise ValueError("Unexpected transfer")
    src = "ctx.eax" if loop else "ctx.esi + 4u"
    dst = "ctx.ecx - 32u" if loop else "0x256f08u"
    return f"""#ifndef THPS_REFERENCE_GE21
    if (const uint32_t src21 = {src}, dst21 = {dst};
        (src21 & 0x03ffffffu) <= 0x04000000u - 60 &&
        (dst21 & 0x03ffffffu) <= 0x04000000u - 48) [[likely]] {{
        const auto* in21 = base + thps_va(src21);
        auto* out21 = base + thps_va(dst21);
{code}    }} else
""" + REF + block + "    }\n"


def overlay(text):
    raw = original(text)
    if (raw.count(ENTRY) != 1 or any(tag in raw for tag in
            (START, END, "MatrixTail21", "THPS_REFERENCE_GE21", "src21"))):
        raise ValueError("Unexpected ge21 input")
    loop = site(raw, "361EA", "36242", LOOP, 1)
    tail = site(raw, "36250", "362B8", TAIL, 3)
    result = raw.replace(loop, START + rebase(loop, True) + END).replace(tail, CALL)
    shared = START + HELPER + rebase(tail, False) + "}\n" + END
    result = result.replace(ENTRY, shared + ENTRY)
    if text not in (raw, result):
        raise ValueError("Modified ge21 overlay")
    return result
