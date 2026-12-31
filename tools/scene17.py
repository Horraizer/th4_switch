"""Admit direct low D-stack frames to the existing 4928 scene guards."""

# thps_va remaps 64 MiB banks 2 and 60. Keep bits 27 and 29,
# respectively, plus all low 27 bits. Accepted starts fall in the
# first 128 MiB of a 256 MiB block whose bit 29 is clear. Subtracting
# the span from 128 MiB prevents a carry. Each operand of a masked OR
# is bounded by the OR itself. No access order or EA changes.
OLD = "0x7fffffffu"
NEW = "0x2fffffffu"
GUARDS = (
    "((ctx.eax - 4u) | ctx.ebx) & 0x7fffffffu) <= 0x07fffff4u",
    "(ctx.esp + 16u) & 0x7fffffffu) <= 0x07fffff4u",
    "low12 & 0x7fffffffu) <= 0x07ffffecu",
    "low14 & 0x7fffffffu) > 0x07ffffecu",
    "((ctx.esp - 12u) | ctx.esi) & 0x7fffffffu) <= 0x07ffff8cu",
)


def original(text):
    for guard in GUARDS:
        text = text.replace(guard.replace(OLD, NEW), guard)
    return text


def overlay(text, count=None):
    # Accept a previous prepared unit before its pinned generator checks
    # it, or require a specific number of sites in the new fragment.
    raw = original(text)
    if count is not None and sum(raw.count(g) for g in GUARDS) != count:
        raise ValueError("Unexpected scene guard count")
    out = raw
    for guard in GUARDS:
        out = out.replace(guard, guard.replace(OLD, NEW))
    if text != raw and text != out:
        raise ValueError("Mixed scene guards")
    return out
