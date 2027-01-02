"""Create the private Switch overlay from the pinned, unmodified local checkouts."""
from pathlib import Path
import hashlib
import os
import re
import subprocess
import sys
import tomllib
from particles import overlay
import deps
import shadows
import optimize
import resources
import faststate
import dynamic
import geometry
import geometry04
import producer03
import gpu03
import gpu04
import texture05
import texture06
import submit05
import queue06
import vertex06
import timing06
import gpu07
import gpu10
import gpu11
import gpu12
import bind12
import emit12
import queue12
import queue13
import queue11
import stack10
import pack21
import traverse11
import draw11
import draw13
import queue07
import geometry07
import geometry08
import geometry12
import geometry13
import gpu13
import sampler14
import stages14
import gpu14
import geometry14
import queue14
import sync14
import io14
import logic14
import compact15
import queue15
import emit15
import idle15
import revert16
import blend24
import pair17
import movie18
import lock19
import state19
import hybrid19
import queue17
import gpu17
import queue20
import gpu20
import bind22
import shader22
import use22
import slots22
import packet23
import headers24
import marks24
import span24
import mesh25
import queue25
import deko25
import bind26
import state26
import deko26
import state23
import visibility23
import texmap22
import bits21
import ge21
import state21
import uv20
import gpu15
import logic15
import layout03

root = Path(__file__).resolve().parents[1]
os.chdir(root)
refs = Path("refs")
fnr = refs / "fnr"
android = refs / "android"
sdk = refs / "sdk/runtime"
host = fnr / "switch"
runtime = fnr / "sdk/runtime"
work = Path("work")

deps.verify()

def read(path):
    return path.read_text(encoding="utf-8-sig")

def part(path, *ranges):
    data = read(path).splitlines(keepends=True)
    return "".join("".join(data[first-1:last]) for first, last in ranges)

def put(path, text):
    path = work / path
    path.relative_to(work)
    str(path).encode("ascii")
    data = text.encode("ascii", "replace")
    if not path.exists() or path.read_bytes() != data:
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)

def edit(text, old, new):
    if old not in text:
        raise SystemExit("Missing anchor " + old)
    return text.replace(old, new)

# Preserve the original function discovery and ABI configuration. Drop
# smartphone extensions, telemetry and touch controls from the hot path.
config = read(android / "config/game.toml")
keep = {"PushAlloc", "DrawDrain", "PushKick", "ExitGame", "BindPassGuard", "ListInsertGuard", "ArgWalkGuard"}
hooks = [item for item in tomllib.loads(config)["hook"] if item["call"] in keep]
assert {h["call"] for h in hooks} == keep
config = config.split("[[hook]]")[0].rstrip()
config = re.sub(r'(\n#[^\n]*)+$', '', config)
for item in hooks:
    assert item.keys() == {"at", "call"}
    config += '\n\n[[hook]]\nat = 0x%X\ncall = "%s"' % (item["at"], item["call"])
put("thps4.toml", config + "\n")
guest = work / "input/Tony Hawk's Pro Skater 4/default.xbe"
if "--source-only" in sys.argv and "--recompile" in sys.argv:
    raise SystemExit("Choose --source-only or --recompile.")
if "--source-only" not in sys.argv and not guest.is_file():
    raise SystemExit("Supply your Xbox executable at " + guest.as_posix())
if "--source-only" not in sys.argv and hashlib.sha256(guest.read_bytes()).hexdigest() != "9f8a8a3846591b858610420bb19337ef55c9bf80def4a92891301a294c35cf2b":
    raise SystemExit("This build needs the supported THPS4 Xbox default.xbe.")
if "--recompile" in sys.argv:
    subprocess.run(["build/host/xbe_recomp.exe", str(work / "thps4.toml"), str(guest), str(work / "generated"),
                    "--xdk", "refs/sdk/xdk"], check=True)
if "--source-only" not in sys.argv and not (work / "generated/x86_recomp.127.cpp").is_file():
    raise SystemExit("Run prepare.py --recompile first")

# Switch does not directly map the two additional alias windows. Normalize
# only at memory accesses. Never change a pointer value the guest sees.
alias = """
// One 64-byte cache line for all 64 guest banks. Only offsets in the two
// alias windows change. Unsigned addition preserves all 26 low bits and
// wraps the F0 bank onto the same physical memory as the 08 bank.
struct alignas(64) ThpsBankDelta26 {
    uint8_t bytes[64]{};
    constexpr ThpsBankDelta26() {
        bytes[2] = 32 - 2;
        bytes[60] = 64 + 32 - 60;
    }
};
static_assert(sizeof(ThpsBankDelta26) == 64);
#ifdef __ELF__
__attribute__((visibility("hidden")))
#endif
inline constexpr ThpsBankDelta26 thps_bank_delta26{};

static inline constexpr uint32_t thps_va(uint32_t a) noexcept {
    const uint32_t bank = a >> 26;
#if defined(THPS_REFERENCE_ADDRESS26)
    if (bank == 2 || bank == 60) return 0x80000000u | (a & 0x03ffffffu);
    return a;
#else
    return a + (uint32_t(thps_bank_delta26.bytes[bank]) << 26);
#endif
}

"""
for path in runtime.glob("*/*"):
    if not path.is_file() or path.suffix not in (".h", ".cpp", ".inc", ".inl", ".hpp"):
        continue
    sub = path.relative_to(runtime).as_posix()
    if (sub.startswith("app/") and sub != "app/app.h") or sub in {"core/input.cpp", "gpu/d3d12.cpp", "audio/xaudio2.cpp"}:
        continue
    source = sdk / sub if sub in ("xdk/d3d8.cpp", "xdk/d3d8.h") else path
    text = read(source)
    if sub == "cpu/x86_ops.h":
        text = edit(text, "#define X86_MEM8", alias + "#define X86_MEM8")
        for key in ("(uint32_t)(a)", "ctx.edi", "ctx.esi"):
            text = edit(text, "base + " + key, "base + thps_va(" + key + ")")
    if sub == "cpu/dispatch.cpp":
        # This game's empty continuation list needs neither a bitmap nor a
        # bit lookup on each indirect call. Preserve nonempty maps verbatim.
        text = edit(text, "    g_continuation.assign(g_hi - g_lo, false);",
                    "    if (X86Continuations[0]) g_continuation.assign(g_hi - g_lo, false);")
        text = edit(text, "if (target >= g_lo && target < g_hi && g_continuation[",
                    "if (X86Continuations[0] && target >= g_lo && target < g_hi && g_continuation[")
    if sub == "kernel/kernel.h":
        text = edit(text, "g_base + va", "g_base + thps_va(va)")
    if sub == "kernel/memory.h":
        text = edit(text, "constexpr uint32_t kUserLow", "constexpr uint32_t kMirrorBase = 0x08000000;\nconstexpr uint32_t kUserLow")
    if sub == "kernel/memory.cpp":
        text = edit(text, "return (va >= kContiguousBase", "return (va >= kMirrorBase && va < kMirrorBase + kPhysicalSize) ||\n           (va >= kContiguousBase")
        text = edit(text, "g_user.Init(kUserLow, kUserHigh - kUserLow);", "g_user.Init(kUserLow, kUserHigh - kUserLow);\n    g_user.Remove(kMirrorBase, kPhysicalSize);")
    if sub == "xdk/d3d8.cpp":
        sig = "void AddRef(X86Context& ctx, uint32_t res) {"
        text = edit(text, sig, read(Path("tools/device_ref06.inc")) + "\n" + sig)
        for name, add in [("AddRef", "true"), ("Release", "false")]:
            call = "GUEST_CALL(D3D_Internal" + name + ", ctx, {res});"
            text = edit(text, call, f"if (!TryDeviceRef<{add}>(ctx, res)) " + call)
        text = edit(text, "g_base + p + 12", "g_base + thps_va(p + 12)")
        text = edit(text, part(source, (12, 17)), "")
        text = edit(text, part(source, (541, 568)), "")
        # CDevice_KickOff is replaced by HLE. The guest prefix alone never runs.
        text = edit(text, "using namespace kernel;", "void PushKick(X86Context&, uint8_t*);\nusing namespace kernel;")
        text = edit(text, "HLE_FASTCALL(CDevice_KickOff, 0) { return 0; }", "HLE_FASTCALL(CDevice_KickOff, 0) { ::PushKick(ctx, kernel::g_base); return 0; }")
    if sub == "xdk/xnet.cpp":
        # Do not expand the compatibility header's select macro inside the
        # HLE symbol name. Use a function-like macro for host calls only.
        text = edit(text, "using kernel::HostPtr;", "#if defined(__SWITCH__) && defined(select)\n#undef select\n#define select(...) ws_select(__VA_ARGS__)\n#endif\nusing kernel::HostPtr;")
        text = text.replace("#ifdef __SWITCH__", "#if defined(__SWITCH__) || defined(THPS_SMOKE)")
    if sub == "kernel/files.cpp":
        mount = part(sdk / sub, (216, 224)).replace("title_id", "0x41560017u")
        text = edit(text, part(path, (299, 299)), part(path, (299, 299)) + mount)
    if sub == "gpu/state.h":
        text = edit(text, "    Viewport viewport;", part(sdk / sub, (178, 181)) + "    Viewport viewport;")
    if sub == "gpu/shaders.h":
        text = edit(text, "    float wv[16];", "    float vattr[16][4];\n    float wv[16];")
    if sub == "gpu/shaders.cpp":
        text = edit(text, "    float4x4 wv;", "    float4 vattr[16];\n    float4x4 wv;")
        text = edit(text, part(path, (135, 135)), part(sdk / sub, (136, 136)))
    text = optimize.runtime(sub, overlay(sub, text, edit, read), edit)
    text = resources.runtime(sub, text, edit)
    text = geometry.runtime(sub, text, edit)
    text = geometry04.runtime(sub, text, edit)
    text = layout03.runtime(sub, text, edit)
    if sub == "kernel/threads.cpp":
        text = edit(text, "void NameHostThread(const char* name)", "void NameHostThread(const char* name, [[maybe_unused]] bool guest = false)")
        text = edit(text, "NameHostThread(name);", "NameHostThread(name, true);")
        text = edit(text, "if (fnr3_place_thread) fnr3_place_thread(2);  // off the title thread's core; it moves itself back",
                    "if (!guest && fnr3_place_thread) fnr3_place_thread(2);")
        text = edit(text, "(render, vertical blank, audio mixing) keep every core.", "(render, vertical blank, audio mixing) use their own policy.")
    text = faststate.runtime(sub, text, edit)
    text = producer03.runtime(sub, text, edit)
    text = submit05.runtime(sub, text, edit)
    text = queue06.runtime(sub, text, edit)
    text = vertex06.runtime(sub, text, edit)
    text = gpu07.runtime(sub, text, edit)
    text = timing06.runtime(sub, text, edit)
    text = queue07.runtime(sub, text, edit)
    text = geometry07.runtime(sub, text, edit)
    text = draw11.runtime(sub, text, edit)
    if sub == "gpu/render_thread.cpp":
        text = queue11.overlay(text, edit)
        text = queue12.runtime(sub, text, edit)
        text = queue13.runtime(sub, text, edit)
    text = draw13.runtime(sub, text, edit)
    text = sync14.runtime(sub, text, edit)
    text = io14.runtime(sub, text, edit)
    text = geometry08.runtime(sub, text, edit)
    text = queue15.runtime(sub, text, edit)
    text = idle15.runtime(sub, text, edit)
    text = revert16.runtime(sub, text, edit)
    text = blend24.runtime(sub, text, edit)
    text = pair17.runtime(sub, text, edit)
    text = movie18.runtime(sub, text, edit)
    text = queue17.runtime(sub, text, edit)
    text = queue20.runtime(sub, text, edit)
    text = lock19.runtime(sub, text, edit)
    text = state19.runtime(sub, text, edit)
    text = hybrid19.runtime(sub, text, edit)
    text = state21.runtime(sub, text, edit)
    text = use22.runtime(sub, text, edit)
    text = slots22.runtime(sub, text, edit)
    text = state23.runtime(sub, text, edit)
    text = packet23.runtime(sub, text, edit)
    text = headers24.runtime(sub, text, edit)
    text = marks24.runtime(sub, text, edit)
    text = span24.runtime(sub, text, edit)
    text = mesh25.runtime(sub, text, edit)
    text = queue25.runtime(sub, text, edit)
    text = bind26.runtime(sub, text, edit)
    text = state26.runtime(sub, text, edit)
    put("runtime/" + sub, compact15.runtime(sub, text, edit))

put("runtime/xdk/lock19.h", read(Path("tools/lock19.h")))

put("runtime/gpu/equal13.h", read(Path("tools/equal13.h")))
put("runtime/gpu/geometry08.h", queue14.overlay(read(Path("tools/geometry08.h")), edit))

put("runtime/gpu/cpu06.h", read(Path("tools/cpu06.h")))

put("runtime/gpu/hud.h", read(Path("tools/hud.h")))
put("runtime/gpu/movie18.h", read(Path("tools/movie18.h")))
put("switch/render_cache.h", read(Path("tools/render_cache.h")))
put("switch/fps_toggle.h", read(Path("tools/fps_toggle.h")))
put("runtime/gpu/depth_bias.h", read(Path("tools/depth_bias.h")))

switch_files = "audio.cpp cores.cpp deko.cpp dk_core.cpp dk_core.h dk_glsl.cpp dk_glsl.h gfx_common.h host.h stubs.cpp ui.cpp vk_shader.cpp vk_shader.h"
for path in [host / name for name in switch_files.split()] + list((host / "compat").rglob("*")):
    if path.is_dir():
        continue
    text = read(path)
    if path.name == "cores.cpp":
        text = read(Path("tools/cores.cpp"))
    if path.name == "audio.cpp":
        text = optimize.audio(text, edit)
    if path.name == "gfx_common.h":
        text = optimize.gfx_common(text, edit)
        # Let the compiler specialize 4- and 64-byte texture samples across
        # the original TU boundary. Same pinned hash, byte offsets and seed.
        alg = read(work / "runtime/gpu/shaders.cpp").split("uint64_t Hash(", 1)[1].split("\n}", 1)[0]
        alg = "inline uint64_t TextureHash(" + alg + "\n}\n"
        text = edit(text, "uint64_t MemSig(", alg + "\nuint64_t MemSig(")
        text = edit(text, "sig = Hash(sample,", "sig = TextureHash(sample,")
        text = edit(text, "sig = Hash(p + uint64_t(total - kBytes)", "sig = TextureHash(p + uint64_t(total - kBytes)")
        text = edit(text, "Hash(&total, sizeof(total))", "TextureHash(&total, sizeof(total), 1469598103934665603ull)")
        text = edit(text, "Hash(&total, sizeof(total), 0x5A3D)", "TextureHash(&total, sizeof(total), 0x5A3D)")
        text = texture06.common(text, edit)
        text = uv20.common(text, edit)
    if path.name == "ui.cpp":
        text = text.split("    io.BackendFlags |=")[0] + "}\n}  // namespace ui\n"
    if path.name == "deko.cpp":
        text = resources.deko(optimize.deko(shadows.deko(text, edit), edit), edit)
        # Initialize the font and GPU resources once, even for hidden startup.
        text = edit(text, '#include "host.h"', '#include "host.h"\nnamespace host { bool ShowFps(); }')
        text = edit(text, '#include "menu.h"', "")
        text = edit(text, " || !menu::Visible()", " || !host::ShowFps()")
        text = edit(text, "../third_party/smaa/", "smaa/")
        text = edit(text, "FNR3_dk_", "THPS4_dk_")
        text = edit(text, "FillSurfaceConstants(s, size, c);", "FillSurfaceConstants(s, size, c);\n        std::memcpy(c.vattr, s.vattr.data(), sizeof(c.vattr));")
        text = edit(text, "host::OverlaysFrame(swap_w_, swap_h_);", "")
        text = edit(text, "host::OverlaysSecond(fps1, sum / n10);", 'if (overlay_at <= 5) LOGR("THPS4: %.2f presents/s, average %.2f", fps1, sum / n10);')
        text = dynamic.deko(text, edit)
        text = gpu03.deko(text, edit)
        text = gpu04.deko(text, edit)
        # Failure erases tx and returns immediately. Successful creation
        # initializes it in place, so avoid a second map lookup.
        text = edit(text, "Tex& t = textures_[key];", "Tex& t = tx;")
        text = texture05.deko(text, edit)
        text = texture05.upload(text, edit)
        text = timing06.deko(text, edit)
        text = texture06.deko(text, edit)
        text = gpu07.deko(text, edit)
        text = gpu10.deko(text, edit)
    text = geometry08.switch(path.name, text, edit)
    if path.name == "deko.cpp":
        text = edit(text, '#include "gfx_common.h"', '#include "gfx_common.h"\n' + read(Path("tools/uv09.inc")))
        text = edit(text, "    uint64_t static_bytes_ = 0;", "    StaticUV uv_cache_;\n    uint64_t static_bytes_ = 0;")
        text = edit(text, "    DkGpuAddr vbuf[16];", "    bool static_uv = false;\n    DkGpuAddr vbuf[16];")
        text = edit(text, "                vbuf[i] = addr;", """                if (i == 0) static_uv = true;
                vbuf[i] = addr;""")
        text = edit(text, "AnyStageWraps(s) && UnitTexcoords(s, a);",
                    "AnyStageWraps(s) && (static_uv ? uv_cache_.Unit(s, a) : UnitTexcoords(s, a));")
        text = gpu11.deko(text, edit)
        text = gpu12.deko(text, edit)
        text = gpu13.deko(text, edit)
        text = gpu14.deko(text, edit)
        text = sampler14.deko(text, edit)
        text = stages14.deko(text, edit)
        text = gpu15.deko(text, edit)
        text = gpu17.deko(text, edit)
        text = gpu20.deko(text, edit)
        text = bind22.deko(text, edit)
        text = texmap22.deko(text, edit)
        text = blend24.deko(text, edit)
        text = deko25.deko(text, edit)
        text = deko26.deko(text, edit)
        text = '#include "fps_toggle.h"\n' + text
        text = edit(text, "        uint64_t gap = now_ns - last_present_ns_;",
                    "        uint64_t gap = now_ns - last_present_ns_;\n        thps::frame_history.Push(gap);")
    put("switch/" + path.relative_to(host).as_posix(), text)

# Keep the regular 4-port libnx input route and vibration. No corner menu.
text = part(host / "input.cpp", (7, 16), (18, 18), (21, 115), (167, 183), (186, 192), (196, 248))
# Poll can run several times per frame. Filter under g_lock, before disconnect grace.
text = edit(text, "        Read(g_pads[port], p, port);",
            "        Read(g_pads[port], p, port);\n        thps::fps_toggle.Filter(port, p);")
text = "namespace host { void ProfileRT(bool down); }\n" + text
text = edit(text, "        thps::fps_toggle.Filter(port, p);",
            "        thps::fps_toggle.Filter(port, p);\n        if (!port) host::ProfileRT(p.analog[7] != 0);")
put("switch/input.cpp", '#include "fps_toggle.h"\n' + text.replace("menu::Port()", "0"))
text = '// Accept only the supported Xbox image from sdmc:/switch/thps4-nx/game.\n' + part(host / "game_files.cpp", (4, 150)).replace("45410086", "41560017")
text = edit(text, "title == kTitleId;", 'title == kTitleId && xbe.size() == 1904640 && sha == "329011af5d066f99cf60bbbd6d22bcf8d034918d";')
text = edit(text, "accepted by title ID", "matched THPS4 Xbox executable").replace("wrong title or invalid XBE", "unsupported executable")
text = re.sub(r'// the XBE title identity[^\n]*\n//[^\n]*', '// Check the certificate before matching the pinned XBE.', text)
put("switch/game_files.cpp", text)

# Retain the Switch platform and crash log. Skip the boxing game's menus,
# updater, overclock controls, plugin integration and alternate title launches.
main = host / "main.cpp"
text = part(main, (3, 25), (28, 29), (32, 35), (38, 45), (48, 73), (78, 91), (93, 123), (127, 132),
            (136, 140))
text = text.rstrip()[:-1] + "};\n"
text += part(main, (144, 194), (199, 200), (202, 204), (208, 212), (215, 351), (449, 511), (542, 569),
             (573, 573), (578, 578))
text += '        Fatal("THPS4 requires full memory. Hold R while launching an installed title, then choose THPS4 in hbmenu.");\n'
text += part(main, (581, 583), (586, 587))
text += '        Fatal("THPS4: copy the supported Xbox default.xbe (41560017) and data into sdmc:/switch/thps4-nx/game.");\n'
text += part(main, (590, 595), (597, 602))
text += '        Fatal("THPS4 failed to boot. Check sdmc:/switch/thps4-nx/logs.");\n'
text += part(main, (604, 606), (614, 642), (644, 644), (648, 651))
text += '            LOGR("app: output %s", docked ? "docked" : "handheld");\n'
text += part(main, (654, 656), (659, 663))
text += "\nvoid ExitGame(X86Context&, uint8_t*) { g_quit = true; }\n"
text = edit(text, "fnr3-nx", "thps4-nx")
text = edit(text, "bool g_core_layout = false;", "bool g_core_layout = true;")
text = texture06.settings(text, edit)
text = geometry08.settings(text, edit)
text = edit(text, '{"state_tracking", gpu::g_track_state}', '{"register_banks", true}')
text = edit(text, "g_texture_check_frames = 8", "g_texture_check_frames = 1")
text = edit(text, 'FNR3_NX_BUILD, FNR3_NX_STAMP', '"THPS4 NX 0.26", "Xbox 4928"')
text = edit(text, part(main, (164, 164)), '    gpu::g_track_state = false;  // The 4928 HLE writes state directly.\n')
text = edit(text, 't["fps_cap"].value_or(s.fps_cap)', 'std::clamp<uint32_t>(t["fps_cap"].value_or(s.fps_cap), 1, 60)')
text = edit(text, 't["render_percent"].value_or(s.render_percent)', 'std::clamp<uint32_t>(t["render_percent"].value_or(s.render_percent), 25, 100)')
text = edit(text, "host::OverlaysDocked(m == AppletOperationMode_Console)", "m == AppletOperationMode_Console")
text = text.replace("30 frames a second", "60 frames a second")
text = edit(text, "bool g_wide = true;", "bool g_show_fps = false;\nbool g_wide = true;")
text = edit(text, "    toml::table t{{", '    toml::table t{{"show_fps", g_show_fps},\n                  {')
text = edit(text, "    s.vsync = t[", '    g_show_fps = t["show_fps"].value_or(false);\n    s.vsync = t[')
text = edit(text, part(main, (337, 350)), '    io.BackendPlatformName = "switch_libnx";\n    io.Fonts->AddFontDefault();\n')
text = text.replace("fnr3.elf", "thps4.elf")
text += """
namespace host {
bool ShowFps() { return thps::fps_toggle.Visible(g_show_fps); }
void FpsUi(double fps) {
    const auto mode = thps::fps_toggle.Display(g_show_fps);
    if (mode == thps::FpsToggle::Hidden) return;
    auto* draw = ImGui::GetForegroundDrawList();
    const auto dim = ImGui::GetIO().DisplaySize;
    const float scale = dim.y / 720.0f;
    char msg[80];
    if (mode == thps::FpsToggle::Timing) {
        const auto& history = thps::frame_history;
        const float left = (dim.x - 380 * scale) * 0.5f;
        const float x = left + 10 * scale;
        const float bottom = 61 * scale;
        const auto white = IM_COL32_WHITE;
        const auto normal = IM_COL32(108,230,185,255);
        const auto late = IM_COL32(255,196,69,255);
        const auto slow = IM_COL32(255,91,83,255);
        draw->AddRectFilled({left, 5*scale}, {left+380*scale, 67*scale}, IM_COL32(0,0,0,190), 4*scale);
        if (fps > 0) std::snprintf(msg, sizeof(msg), "%.1f FPS", fps);
        else std::snprintf(msg, sizeof(msg), "-- FPS");
        draw->AddText(ImGui::GetFont(), 17*scale, {x, 8*scale}, white, msg);
        const auto ms = [&](uint64_t ns, bool peak) {
            const char* label = peak ? "MAX " : "";
            if (!ns) std::snprintf(msg, sizeof(msg), "%s-- ms", label);
            else if (ns >= 1000000000ull) std::snprintf(msg, sizeof(msg), "%s>=1 s", label);
            else std::snprintf(msg, sizeof(msg), "%s%.2f ms", label, double(ns) / 1e6);
            draw->AddText(ImGui::GetFont(), 17*scale, {x+(peak?220:106)*scale, 8*scale},
                          ns > 25000000 ? slow : ns > 18000000 ? late : normal, msg);
        };
        ms(history.Latest(), false);
        ms(history.Peak(), true);
        for (unsigned i = 0; i < history.count; ++i) {
            const auto ns = history.At(i);
            if (!ns) continue;
            float h = ns >= 40000000 ? 32.0f : float(ns) * 0.0000008f;
            const float px = x + i * 6 * scale;
            draw->AddRectFilled({px, bottom - h*scale}, {px + 5*scale, bottom},
                                ns > 25000000 ? slow : ns > 18000000 ? late : normal);
        }
        const float line = bottom - (800.0f / 60) * scale;
        draw->AddRectFilled({x,line}, {x+360*scale,line+scale}, IM_COL32(255,255,255,180));
        return;
    }
    if (fps <= 0) return;
    float left = (dim.x - 110 * scale) * 0.5f;
    std::snprintf(msg, sizeof(msg), "%4.1f FPS", fps);
    draw->AddRectFilled({left, 5*scale}, {left+110*scale, 32*scale}, IM_COL32(0,0,0,175), 4*scale);
    draw->AddText(ImGui::GetFont(), 20*scale, {left+10*scale, 8*scale}, IM_COL32_WHITE, msg);
}
}
"""
put("switch/profiler19.cpp", read(Path("tools/profiler19.cpp")))
text = edit(text, "bool g_core_layout = true;", "bool g_profile = false;\nbool g_core_layout = true;")
text = edit(text, '{"core_layout", g_core_layout},',
            '{"core_layout", g_core_layout},\n                  {"profile", g_profile},')
text = edit(text, '    g_core_layout = t[', '    g_profile = t["profile"].value_or(false);\n    g_core_layout = t[')
text = edit(text, "    app::LogSystem();", """    app::LogSystem();
#ifdef THPS_PGO_GENERATE
    g_profile = false;
    LOGR("cpu19: PGO training build");
#endif
    const auto* nroId = reinterpret_cast<const uint8_t*>(&_start) + 0x40;
    char buildId[41];
    for (int i = 0; i < 20; ++i) std::snprintf(buildId + i*2, 3, "%02x", unsigned(nroId[i]));
    LOGR("cpu19: build %s", buildId);
    LOGR("cpu19: core_layout=%d profile=%d", int(g_core_layout), int(g_profile));""")
text = edit(text, "    auto alive =", """    if (g_profile) host::StartProfiler();
    auto alive =""")
text = edit(text, "    logx::Flush();\n    kernel::Shutdown(0);",
            "    host::StopProfiler();\n    logx::Flush();\n    kernel::Shutdown(0);")
text = "extern \"C\" void _start(void);\nnamespace host { void StopProfiler(); }\n" + text
put("switch/main.cpp", '#include "fps_toggle.h"\n' + text)

game = android / "src/game"
hooks = '#include <atomic>\n'
hooks += part(game / "hooks.cpp", (4, 4), (16, 17), (25, 32), (107, 134), (716, 722), (724, 726),
              (729, 744), (759, 759), (761, 763), (765, 767), (880, 932))
hooks += part(game / "bridge.cpp", (904, 907), (924, 951))
hooks = edit(hooks, "once per system per frame, after the previous system's", "before system iteration. A previously completed")
put("src/switch_prompts.h", read(Path("tools/switch_prompts.h")))
put("src/hooks.cpp", resources.hooks(hooks, edit) + read(Path("tools/presentation.inc")) + "\n" + read(Path("tools/point04.inc")))
unit = "generated/x86_recomp.6.cpp"
if (work / unit).is_file():
    put(unit, logic15.overlay(read(work / unit), edit))
unit = "generated/x86_recomp.25.cpp"
if (work / unit).is_file():
    put(unit, logic14.overlay(read(work / unit), edit))
unit = "generated/x86_recomp.9.cpp"
if (work / unit).is_file():
    put(unit, resources.guarded_insert(read(work / unit)))
for number in stack10.SITES:
    unit = f"generated/x86_recomp.{number}.cpp"
    if (work / unit).is_file():
        text = stack10.overlay(number, read(work / unit))
        if number == 14:
            text = geometry12.overlay(text, edit)
        if number == 16:
            text = bind12.overlay(text, edit)
            text = geometry14.overlay(text, edit)
            text = shader22.overlay(text)
        put(unit, text)
        put("generated/stack10.h", read(Path("tools/stack10.h")))
for number in blend24.PINS:
    unit = work / f"generated/x86_recomp.{number}.cpp"
    if unit.is_file():
        blend24.check(number, read(unit))

for number in revert16.PINS:
    unit = f"generated/x86_recomp.{number}.cpp"
    if (work / unit).is_file():
        put(unit, revert16.overlay(number, read(work / unit)))
unit = "generated/x86_recomp.94.cpp"
if (work / unit).is_file():
    put(unit, bits21.overlay(read(work / unit)))
unit = "generated/x86_recomp.14.cpp"
if (work / unit).is_file():
    put(unit, ge21.overlay(pair17.overlay(read(work / unit))))
unit = "generated/x86_recomp.20.cpp"
if (work / unit).is_file():
    put(unit, emit12.overlay(read(work / unit), edit))
unit = "generated/x86_recomp.16.cpp"
if (work / unit).is_file():
    full = read(work / unit)
    begin = full.index("X86_FUNC(__imp__sub_0003A350)")
    finish = full.index("X86_WEAK_FUNC(sub_0003A350,", begin)
    text = full[begin:finish]
    start = "loc_0003A3A4:"
    end = "\t// 0003A3DF mov edi,"
    if text.count(start) != 1 or text.count(end) != 1:
        raise ValueError("Unexpected visibility test in " + unit)
    include = '#include "occlusion05.inc"\n'
    if include not in text:
        text = edit(text, start, include + start)
        text = edit(text, end, "thps_occ_hit:\n" + end)
    put(unit, visibility23.overlay(full[:begin] + text + full[finish:]))
    planes = read(Path("tools/occlusion05.inc"))
    put("generated/occlusion05.inc", planes)
    put("generated/visibility23.inc", visibility23.helper(planes))
for number, name, label in (
        (17, "sphere07", "\t// 0003C2E9 fld [esp+0x14]"),
        (92, "matrix07", "loc_00126AED:")):
    unit = f"generated/x86_recomp.{number}.cpp"
    if (work / unit).is_file():
        text = read(work / unit)
        include = f'#include "{name}.inc"\n'
        if include not in text:
            text = edit(text, label, include + label)
        if text.count(include + label) != 1:
            raise ValueError("Unexpected math hook in " + unit)
        if number == 17:
            text = traverse11.overlay(text, edit)
            text = geometry13.overlay(text, edit)
            put("generated/sphere20.inc", read(Path("tools/sphere20.inc")))
        if number == 92:
            text = emit15.overlay(text, edit)
        put(unit, text)
        put("generated/" + name + ".inc", read(Path("tools") / (name + ".inc")))
put("src/game_info.cpp", """#include "app/app.h"

#ifdef __SWITCH__
namespace host { void FpsUi(double); }
#endif
namespace app {
const GameInfo kGame = {
    .title = L"Tony Hawk's Pro Skater 4",
    .short_title = L"THPS4",
    .name = L"THPS4",
    .log = "thps4",
    .settings = "thps4-settings.toml",
    .splash = L"splash",
    .missing = L"Missing Xbox files",
    .images = {{"default.xbe", "THPS4"}},
#ifdef __SWITCH__
    .ui = &host::FpsUi,
#endif
};
}
""")


# PC validation only. Capture HLSL from the game's actual draw commands
# and use the same guest vertex conversion options as deko3d.
harness = fnr / "sdk/harness"
text = read(harness / "null_backend.cpp")
text = edit(text, '#include "reference_renderer.h"', '#include "reference_renderer.h"\n#include "sample.h"')
text = edit(text, "        draws_++;", "        draws_++;\n        sample::Observe(s, prim, start, count, indices);")
text = edit(text, "        return true;\n    }\n    void Clear", "        sample::Begin();\n        return true;\n    }\n    void Clear")
text = edit(text, "namespace gpu {", "namespace gpu {\nconst uint8_t* TestStream(const State&);")
text = edit(text, "        if (s.streams[0].vb) {", "        if (s.streams[0].vb || (prim == 8 && s.streams[0].stride)) {")
text = edit(text, "uint32_t data = mem::VirtualFromPhysical(kernel::R32(s.streams[0].vb + 4)) + start * s.streams[0].stride;",
            "const uint8_t* data = TestStream(s);\n            if (!data) return;\n            data += start * s.streams[0].stride;")
text = edit(text, "uint32_t v = kernel::R32(data + i * 4);", "uint32_t v;\n                std::memcpy(&v, data + i * 4, 4);")
put("test/null_backend.cpp", text)
common = host / "gfx_common.h"
put("test/shader_source.inc", part(common, (127, 134), (143, 162), (199, 201), (289, 293), (328, 360)))
put("test/post.inc", part(host / "deko.cpp", (76, 288)).replace("../third_party/smaa/", "smaa/"))
test_vertex = read(work / "runtime/gpu/vertex.cpp")
test_vertex = edit(test_vertex, "if (kRawVertices && g_native_polygons.load", "if (g_native_polygons.load")
test_vertex = edit(test_vertex, "bool raw = kRawVertices &&", "bool raw = g_native_polygons.load() &&")
test_vertex += """
namespace gpu {
const uint8_t* TestStream(const State& s) {
    if (!s.streams[0].vb && !(t_copies && (*t_copies)[0].data)) return nullptr;
    return StreamData(s, 0);
}
}
"""
put("test/vertex.cpp", test_vertex)
test_device = read(work / "runtime/xdk/d3d8.cpp")
test_device = edit(test_device, "constexpr bool kRenderThread = XBE_RENDER_THREAD;", 'const bool kRenderThread = !std::getenv("REF") || !std::atoi(std::getenv("REF"));')
test_device = edit(test_device, "if (kRenderThread) g_backend =", "if (kRenderThread) gpu::g_draw_copy = true;\n        if (kRenderThread) g_backend =")
put("test/d3d8.cpp", test_device + "\n" + read(Path("tests/particles.inc")))
app = read(harness / "app_headless.cpp")
app = edit(app, "bool Widescreen() { return true; }", "bool Widescreen() { return !std::getenv(\"THPS_STANDARD\"); }\nstd::string SystemLanguage() { return \"en\"; }")
app = edit(app, "void Pace() {}", """void Pace() {
    using clock = std::chrono::steady_clock;
    static auto next = clock::now();
    next += std::chrono::nanoseconds(1000000000 / 60);
    if (next < clock::now()) next = clock::now();
    std::this_thread::sleep_until(next);
}""")
put("test/app_headless.cpp", app)

# The stock CPU reference path decodes P8 with a null palette. Use the same
# palette and palette cache key as the deko3d path for THPS4's menu and HUD.
ref = '#include "gpu/hud.h"\n#include "app/app.h"\n' + read(harness / "reference_renderer.cpp")
ref = edit(ref, "    std::vector<Shaded> verts(as.vertex_count);", """    const auto canvas = thps::Layout(float(gw), app::Widescreen(), gw, gh, s.vs_handle,
                                     s.textures[0] != 0, mat.info[0].rect, false);
    std::vector<Shaded> verts(as.vertex_count);""")
ref = edit(ref, "o.pos = V(q[0], q[1],", "o.pos = V(canvas.Map(q[0], float(gw)), q[1],")
ref = edit(ref, "        bottom = std::min(bottom, int(s.scissors[3]));\n    }", """        bottom = std::min(bottom, int(s.scissors[3]));
    }
    left = int(std::ceil(canvas.Map(float(left), float(gw)) - 0.5f));
    right = int(std::ceil(canvas.Map(float(right), float(gw)) - 0.5f));""")
ref = edit(ref, "std::shared_ptr<Image> FindImage(uint32_t header) {",
           part(common, (301, 316)) + "\nstd::shared_ptr<Image> FindImage(uint32_t header, const State& s, int stage) {")
ref = edit(ref, "    if (auto it = g_images.find(key);",
           "    StagePalette palette;\n    ReadStagePalette(s, stage, d, palette);\n    key ^= palette.hash;\n    if (auto it = g_images.find(key);")
ref = edit(ref, "FindImage(s.textures[size_t(i)])", "FindImage(s.textures[size_t(i)], s, i)")
ref = edit(ref, "DecodeLevel(d, 0, f, guest, nullptr,", "DecodeLevel(d, 0, f, guest, palette.va ? palette.colours : nullptr,")
# The CPU rasterizer casts projected coordinates to int. Clip X and Y
# while still homogeneous, so an edge through w=0 cannot overflow bounds.
ref = edit(ref, "Clip poly[4];", "Clip poly[10];")
ref = edit(ref, "Screen sv[4];", """for (int plane = 0; plane < 4 && corners; ++plane) {
            Clip clipped[10];
            int n = 0;
            auto dist = [&](const Clip& p) -> double {
                double w = p.h[3];
                if (plane == 0) return p.h[0] - left * w;
                if (plane == 1) return right * w - p.h[0];
                if (plane == 2) return p.h[1] - top * w;
                return bottom * w - p.h[1];
            };
            for (int j = 0; j < corners; ++j) {
                const Clip &p = poly[j], &q = poly[(j + 1) % corners];
                double dp = dist(p), dq = dist(q);
                if (dp >= 0) clipped[n++] = p;
                if ((dp >= 0) == (dq >= 0)) continue;
                double t = dp / (dp - dq);
                Clip& m = clipped[n++];
                for (int k = 0; k < 4; ++k) {
                    m.h[k] = float(p.h[k] * (1-t) + q.h[k] * t);
                    for (int a = 0; a < kAttrs; ++a)
                        m.attr[a][k] = float(p.attr[a][k] * (1-t) + q.attr[a][k] * t);
                }
            }
            std::copy(clipped, clipped + n, poly);
            corners = n;
        }
        if (corners < 3) continue;
        Screen sv[10];""")
ref = edit(ref, "float t = (near_w - p.h[3]) / (q.h[3] - p.h[3]);", "double t = (double(near_w) - p.h[3]) / (double(q.h[3]) - p.h[3]);")
ref = edit(ref, "m.h[j] = p.h[j] + (q.h[j] - p.h[j]) * t;", "m.h[j] = float(p.h[j] * (1-t) + q.h[j] * t);\n            m.h[3] = near_w;")
put("test/reference_renderer.cpp", shadows.reference(ref, edit))
put("test/game_files.cpp", read(work / "switch/game_files.cpp").replace("::stat(iso.c_str(),", "::stat(iso.string().c_str(),"))


# Keep the input of the whole-program pass available to differential tests.
if (work / "generated/x86_recomp.127.cpp").is_file():
    put("packed21/x86_func_mapping.cpp", read(work / "generated/x86_func_mapping.cpp"))
    for i in range(128):
        name = f"x86_recomp.{i}.cpp"
        put("packed21/" + name, pack21.pack(read(work / "generated" / name)))

print("THPS4 Xbox 4928 / Switch and test overlays ready.")
