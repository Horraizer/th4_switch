"""Compile the actual NX decisions and I/O functions with silent in-process service doubles."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
os.chdir(root)
os.environ["PATH"] = "C:/Strawberry/c/bin;" + os.environ["PATH"]
project = Path("work")
def part(name, start, end=None):
    text = (project / name).read_text("ascii")
    a = text.index(start)
    return text[a:text.index(end, a) if end else None]

files = "runtime/kernel/files.cpp"
xapi = "runtime/xdk/xapi.cpp"
deko = "switch/deko.cpp"
source = (project / deko).read_text("ascii")
assert source.count("Module(kBlitHlsl,") == 2 and source.count("vs = blit_[0]") == 2
assert "if (src && gamma_) Sample(lut_);\n    Barrier();" in source
assert "if (!profile) return;\n        t2 = TickNs();" in source and "t = profile ? TickNs() : 0" in source
assert "if (!reuse) BindState(s, a, sh);" in source
assert source.count("    bindings_.Reset();\n    dkCmdBufBindShaders") == source.count("dkCmdBufBindShaders(")-1
for anchor in ["core_.BeginWork(work_);", "DkImageView cv, dv;", "Target* rt = (flags & kClearTarget)"]:
    assert "bindings_.Reset();\n    " + anchor in source
mixer = part("runtime/xdk/dsound.cpp", "void Render(float* out", "int64_t NowMs()")
assert "std::memset(out, 0, frames * 2 * sizeof(float));" in mixer and "std::clamp(out[i], -1.0f, 1.0f)" in mixer
assert "return;" not in mixer
Path("build/smoke").mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory(dir="build/smoke", prefix="platform-") as name:
    tmp = Path(name).resolve()
    pieces = {
        "post": part(deko, "void DekoBackend::SmaaShaders() {", "\n}\n") + "\n}",
        "audio": part("switch/audio.cpp", "namespace audio {"),
        "file": part(files, "using FileBytes =", "struct Link : Object"),
        "stat": part(files, "uint64_t ToFileTime(fs::file_time_type t);", "// host lookup that ignores case") +
                part(files, "uint64_t ToFileTime(fs::file_time_type t) {", "// past 2 GB"),
        "io": part(files, "static uint32_t Finish(", "KERNEL_EXPORT(219") +
              part(files, "KERNEL_EXPORT(211", "KERNEL_EXPORT(226") +
              part(files, "KERNEL_EXPORT(226", "KERNEL_EXPORT(218") +
              part(files, "KERNEL_EXPORT(207", "KERNEL_EXPORT(195") +
              part(files, "KERNEL_EXPORT(198", "KERNEL_EXPORT(200"),
        "input": part(xapi, "struct Handle {", "}  // namespace") +
                 part(xapi, "HLE_STDCALL(XInputOpen", "HLE_STDCALL(XInputGetCapabilities") +
                 part(xapi, "HLE_STDCALL(XInputGetState", "HLE_STDCALL(XInputSetState"),
        "deferred": part("runtime/xdk/d3d8.cpp", "void SyncDeferred()", "float ZScale(")
    }
    # Execute the port's actual input mapping and UI up to the GPU upload.
    main = "switch/main.cpp"
    hid = "switch/input.cpp"
    assert source.count("thps::frame_history.Push(gap);") == 1
    present = part(deko, "void DekoBackend::Present(", "void DekoBackend::LogPerf()")
    assert present.index("gap = now_ns - last_present_ns_;") < present.index("thps::frame_history.Push(gap);") < present.index("DrawUi(image);")
    assert "\n    InitUi();\n" in (project / main).read_text("ascii")
    assert "\n    InitUi();\n" in source and "    DrawUi(image);" in source
    pieces["fps_ui"] = (part(main, "void InitUi() {", "\n}  // namespace") +
                        "\nnamespace host {\n" + part(main, "bool ShowFps() {") +
                        part("switch/ui.cpp", "namespace ui {"))
    pieces["fps_pad"] = (part(hid, "void ReadSingle(", "}  // namespace") +
                         part(hid, "Pad Poll(int port)", "// the motors"))
    pieces["fps_draw"] = (part(deko, "void DekoBackend::DrawUi(int image)", "    const uint32_t vbytes =") +
                          "    (void)image;\n    ++draws;\n}\n")
    # Inject failures at the OS boundary. Keep StatUncached, Stat, HostSize,
    # OpenSize and the guest-facing query functions intact.
    for needle, injected in (("fs::file_size(", "TestFileSize("), ("::fstat(", "TestFstat(")):
        assert pieces["stat"].count(needle) == 1
        pieces["stat"] = pieces["stat"].replace(needle, injected)
    assert "std::fflush(" in pieces["io"]
    pieces["io"] = pieces["io"].replace("std::fflush(", "TestFlush(")
    for key, snippet in pieces.items():
        (tmp / (key + ".inc")).write_bytes((snippet + "\n").encode("ascii"))
    for mode in ("host", "switch"):
        exe = tmp / (mode + ".exe")
        subprocess.run(["g++", "-std=c++20", "-Wall", "-Wextra", "-O2", "-Iwork/runtime", "-Iwork/switch",
                        "-I" + str(tmp), "tests/platform.cpp", "-o", str(exe)] +
                       (["-DTEST_SWITCH"] if mode == "switch" else []), check=True)
        subprocess.run([exe], cwd=tmp, check=True, timeout=25)
        print("PASS", mode, "service doubles")
    imgui = Path("refs/fnr/third_party/imgui")
    exe = tmp / "fps.exe"
    subprocess.run(["g++", "-std=c++20", "-DIMGUI_DISABLE_DEFAULT_SHELL_FUNCTIONS",
                    "-Iwork/runtime", "-Iwork/switch", "-I" + str(tmp), "-I" + str(imgui),
                    "tests/fps.cpp", *[str(imgui / (name + ".cpp")) for name in
                                       ("imgui", "imgui_draw", "imgui_tables", "imgui_widgets")],
                    "-o", str(exe)], check=True)
    subprocess.run([exe], cwd=tmp, check=True, timeout=25)
