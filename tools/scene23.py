"""Use the rounded projection directly for the primary top-zero sphere gate."""
from hashlib import sha256
from pathlib import Path

PIN = "3acad1dd1a57742be9d705dd8354319ee0708a5d0faf8105bb1e938f30668f4e"
PLANE = "162d1a0780d9565ad36ed713fa4be4a50197219f798c8aa64de86ac137a588e8"
POINT = "aa547014ee2a7af80c3f3bcd9e066fa93a3cae0925759a76e4b9a2e794bf73f0"
HEAD = "#ifndef THPS_REFERENCE_SCENE23\n"
TAIL = "#endif  // THPS_REFERENCE_SCENE23\n"


def original(body):
    if "THPS_REFERENCE_SCENE23" not in body:
        return body
    if body.count(HEAD) != 1 or body.count(TAIL) != 1:
        raise ValueError("Broken scene23 markers")
    a, b = body.split(HEAD)
    return a + b.split(TAIL)[1]


def overlay(body, edit, *, legacy=False):
    raw = original(body)
    gate = Path(__file__).with_name("sphere07.inc").read_text("ascii")
    point = Path(__file__).with_name("sphere20.inc").read_text("ascii")
    for src, pin in ((raw, PIN), (gate, PLANE), (point, POINT)):
        if sha256(src.encode("ascii")).hexdigest() != pin:
            raise ValueError("Recheck scene23 sphere path")
    # Run after geometry13 has materialized all pushed words. Keep both
    # rounded guest outputs and all popped x87 slots. TOP=0 lets GCC
    # fold slot permutations and the gate's overwrites into fixed stores.
    start = raw.index("    float xyzw20[4];")
    projection = raw[start:raw.index("#else", start)]
    planes = gate[gate.index("    const double radius"):gate.index("\n}\nthps_sphere_slow:")]
    # frame is the translated SP-16. Keep all 56 bytes in one bank.
    # The original distance-output exclusion uses SP, now frame+16.
    # Read radius after the projection store, never before the pushes.
    fast = """    if (!ctx.top && ctx.esp - 0x2699f0u + 55u > 30u &&
        (ctx.esp & 0x03ffffffu) <= 0x03ffffc8u) [[likely]] {
""" + projection + """    ctx.eax = dst;
    ctx.esp += 16;
    float radius23;
    std::memcpy(&radius23, frame + 52, 4);
"""
    planes = edit(planes, "read20(24)", "double(radius23)")
    for i in range(3):
        planes = edit(planes, f"read20({4*i})", f"double(xyzw20[{i}])")
    # Re-enter the common gate on exceptional inputs with the complete
    # post-transform state. No gate store precedes a slow branch.
    planes = edit(planes, "goto thps_sphere_slow;", "goto projected13;")
    extra = HEAD + fast + planes + "\n    }\n" + TAIL
    previous = raw[:start] + extra + raw[start:]
    import sphere25
    extra = HEAD + sphere25.fused(fast + planes + "\n    }\n", point) + TAIL
    out = raw[:start] + extra + raw[start:]
    if body not in (raw, previous, out):
        raise ValueError("Changed scene23 implementation")
    return previous if legacy else out
