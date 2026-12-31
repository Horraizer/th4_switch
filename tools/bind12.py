"""Specialize the cached texture check without changing any device calls."""
from hashlib import sha256
import scene17

PIN = "7a55e72db249a9712336497fa5e520dcf8d3f9186d8315d4cb6053ffaf623c6b"
CHECK = """#ifndef THPS_REFERENCE_BINDING
    // The 4928 texture helper saves ESI and EDI even on a hit. The
    // intervening texture load can alias a saved word, so keep its order.
    const uint32_t low12 = ctx.esp - 8;
    if ((low12 & 0x7fffffffu) <= 0x07ffffecu) [[likely]] {
        auto* frame = base + low12;
        uint32_t stage, texture;
        std::memcpy(&stage, frame + 12, 4);
        std::memcpy(&texture, frame + 16, 4);
        std::memcpy(frame + 4, &ctx.esi, 4);
        const uint32_t slot = 0x25bcacu + stage * 4;
        std::memcpy(&ctx.eax, base + (stage < 4 ? slot : thps_va(slot)), 4);
        std::memcpy(frame, &ctx.edi, 4);
        // No flag escapes this function. On equality the pops restore
        // untouched registers. A change uses the complete original calls.
        if (ctx.eax == texture) {
            ctx.esp += 4;
            return;
        }
        ctx.esp = low12;
        ctx.esi = stage;
        ctx.edi = texture;
        goto thps_change_texture;
    }
#endif
"""
CHECK = scene17.overlay(CHECK, 1)
JOIN = """#ifndef THPS_REFERENCE_BINDING
thps_change_texture:
#endif
"""


def overlay(text, edit):
    text = scene17.overlay(text)
    raw = text.replace(CHECK, "").replace(JOIN, "")
    first = "X86_FUNC(__imp__sub_0003B280)"
    i = raw.index(first)
    fn = raw[i:raw.index("X86_WEAK_FUNC(sub_0003B280,", i)]
    if raw.count(first) != 1 or sha256(fn.encode("ascii")).hexdigest() != PIN:
        raise ValueError("Unexpected 4928 texture binding")
    entry = "\t// 0003B280 "
    miss = "#ifdef THPS_REFERENCE_STACK\n\t// 0003B295 "
    fast = edit(edit(fn, entry, CHECK + entry), miss, JOIN + miss)
    out = edit(raw, fn, fast)
    if text != raw and text != out:
        raise ValueError("Incomplete texture hook")
    return out
