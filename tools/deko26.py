"""Deko-only negative depth intersection and extent-only constant decode."""
from hashlib import sha256
from pathlib import Path
import re

DRAW = "    if (DepthCopy(s)) return;"
PROBE = """    // DepthCopy requires a depth image at the COLOR destination's
    // backing address. A negative target bit proves absence. Stale or
    // colliding bits always run the original pair of exact lookups.
    if (s.rt.header && s.textures[0] &&
        target_bits_.Maybe(TargetMapKey(mem::VirtualFromPhysical(s.rt.data), true)) &&
        DepthCopy(s)) return;"""
ALIAS = "using DrawTextures = DrawTexturesT<uint32_t, DkImageFormat>;  // views as descriptor slots\n"
EXTENT = """
// The texel helper only consumes width and height. Re-read the current
// container (including its type), even after an earlier bind of this stage.
// thps_va is contiguous inside a 64 MiB bank. Preserve per-word
// address translation on a boundary and use unaligned loads elsewhere.
static bool TexelExtent26(uint32_t header, TextureDesc& d) {
    if ((header & 0x03ffffffu) > 0x04000000u - 20) return Describe(header, d);
    const auto* p = static_cast<const uint8_t*>(kernel::HostPtr(header));
    uint32_t common, fmt, size;
    std::memcpy(&common, p, 4);
    const uint32_t type = common & 0x70000;
    if (type != 0x40000 && type != 0x50000) return false;
    std::memcpy(&fmt, p + 12, 4);
    std::memcpy(&size, p + 16, 4);
    if (size) {
        d.width = (size & 0xfff) + 1;
        d.height = ((size >> 12) & 0xfff) + 1;
    } else {
        d.width = 1u << ((fmt >> 20) & 15);
        d.height = 1u << ((fmt >> 24) & 15);
    }
    return true;
}

"""


def pinned(text, start, end, expected):
    i = text.index(start)
    body = text[i:text.index(end, i)]
    if sha256(body.encode("ascii")).hexdigest() != expected:
        raise ValueError("Recheck deko26 " + start)
    return body


def constants(common):
    # Preserve all bump words and the exact filter/blur math. A non-template
    # overload is selected for Deko only, leaving the shared helper intact.
    pair = pinned(common, "template <class Stages>\nvoid FillTexelConstants", "void MatMul(",
                  "6d1f242fb523d955de287752206b769691b0d45435cbc32624a5564fb305d89d")
    body = pair[pair.index("void FillTextureConstants("):]
    return EXTENT + body.replace("const Stages&", "const DrawTextures&").replace(
        "Describe(", "TexelExtent26(").rstrip() + "\n"


def deko(text, edit, reverse=False):
    common = Path("refs/fnr/switch/gfx_common.h").read_text("utf-8-sig")
    helper = constants(common)
    pinned(text, "bool DekoBackend::DepthCopy(", "    Target& dst = di->second;",
           "3ba77922d0e31035949fd8e65932f7e90d6e3aeabcfa1cc0c5a351c179453a53")
    if (len(re.findall(r"\btargets_\b", text)) != 24 or text.count("targets_[") != 1 or
            text.count("Target& ref = targets_[key];\n    target_bits_.Add(key);") != 1 or
            text.count("    targets_.clear();\n    target_bits_ = {};") != 1 or
            text.count("        FillTextureConstants(s, stages, c);") != 1):
        raise ValueError("Recheck deko26 target tracking or constants")
    applied = PROBE in text
    if (text.count(ALIAS) != 1 or text.count(ALIAS + helper) != int(applied) or
            text.count(DRAW) != int(not applied) or text.count(PROBE) != int(applied) or
            text.count("static bool TexelExtent26(") != int(applied)):
        raise ValueError("Unexpected deko26 anchors")
    if applied == reverse:
        for a, b in ((ALIAS, ALIAS + helper), (DRAW, PROBE)):
            text = edit(text, b, a) if reverse else edit(text, a, b)
    return text
