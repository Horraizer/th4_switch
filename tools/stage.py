"""Verify the linked Switch binary and stage a private SD tree. No devices."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import struct

root = Path(__file__).resolve().parents[1]
os.chdir(root)

def check(condition, message):
    if not condition:
        raise SystemExit("FAIL " + message)

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def verify_metrics(data):
    for marker in (b"perf: sampled CPU phases", b"cpu: screen acquire",
                   b"cpu: title between frame waits", b"cpu: full signatures reused"):
        check(marker in data, "missing runtime marker " + marker.decode("ascii"))

def verify_nro(path):
    data = path.read_bytes()
    check(b"THPS4 NX 0.24" in data and b"Switch button font active" in data, "0.24 presentation")
    check(b"THPS4: shadow pass recorded" in data, "shadow path diagnostic")
    check(b"static vertices" in data and b"static vertex bindings" in data, "geometry cache markers")
    verify_metrics(data)
    check(b'cpu19: core_layout=' in data and b'cpu19: PGO training build' not in data, 'normal CPU build')
    check(b"silent mixer clock" in data, "optimized switch runtime")
    check(b"verified headers:" not in data and b"verified batches:" not in data, "no host diagnostics")
    check(data[16:20] == b"NRO0", "NRO header")
    end = struct.unpack_from("<I", data, 24)[0]
    check(0x80 < end < len(data) and data[end:end + 4] == b"ASET", "ASET")
    at = 0
    for slot in range(3):
        offset, size = struct.unpack_from("<II", data, 32 + slot * 8)
        check(size and offset == at and offset + size <= end, "NRO segment layout")
        at += size
    check(at == end, "NRO size")
    offset, size = struct.unpack_from("<QQ", data, end + 24)
    nacp = data[end+offset:end+offset+size]
    check(len(nacp) == size == 0x4000 and nacp == Path("build/nx/thps4.nacp").read_bytes(), "NACP record")
    check(nacp.startswith(b"Tony Hawk's Pro Skater 4\0") and nacp[0x3060:].startswith(b"0.24\0"), "NACP identity")
    elf = Path("build/nx/thps4.elf")
    with elf.open("rb") as f:
        header = f.read(20)
    check(header[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<H", header, 18)[0] == 183, "ELF AArch64")
    nm = Path("logs/nm.txt").read_text("ascii")
    check(len(re.findall(r"(?m)^[0-9a-f]+ [TW] sub_[0-9A-F]{8}$", nm)) == 8950, "function map")
    for key in (" T dkDeviceCreate", " T dkQueueSubmitCommands", "DekoBackend::Draw(", "DekoBackend::Present(",
                "Threaded::DrawLists(", "QuadPacket(", " T sub_00116D90", " T sub_0012628D", " T PushAlloc(", " T DrawDrain(", " T PushKick(", " T host::FpsUi("):
        check(key in nm, "linked symbol " + key)
    print("AArch64 NRO, ASET, NACP, guest symbols, deko3d and FPS UI OK")
    print("NRO", len(data), sha(path))

def cache_files(folder):
    files = sorted(folder.glob("*.dk2"))
    check(files, "empty shader cache")
    for f in files:
        check(re.fullmatch(r"[a-f0-9]{16}_2[.]dk2", f.name), "cache name")
        data = f.read_bytes()
        magic, head, ctrl, code, off, programs = struct.unpack_from("<6I", data)
        check(magic == 0x48534b44 and programs == 1 and 24 <= head <= ctrl and off < ctrl and code
              and ctrl + code == len(data), "DKSH " + f.name)
        spv = f.with_suffix(".spv")
        check(spv.read_bytes().startswith(b"\x03\x02\x23\x07") and spv.stat().st_size % 4 == 0, "SPIR-V")
        yield f
        yield spv

def manifest(folder):
    return {p.relative_to(folder).as_posix(): sha(p) for p in sorted(folder.rglob("*")) if p.is_file()}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", default="sd")
    parser.add_argument("--cache", help="Optional checked DKSH and SPIR-V folder")
    parser.add_argument("--check", action="store_true", help="Read only. Verify the staged copy.")
    args = parser.parse_args()
    check(re.fullmatch("[A-Za-z0-9_-]+", args.name), "unsafe output name")
    sd = Path("out") / args.name
    dst = sd / "switch/thps4-nx"
    orig = Path("work/input/Tony Hawk's Pro Skater 4")
    nro = Path("build/nx/thps4.nro")
    verify_nro(nro)
    files = list(cache_files(Path(args.cache))) if args.cache else []
    for p in list(orig.rglob("*")) + files:
        check(str(p).isascii() and not p.is_symlink(), "source path")
    source = manifest(orig)
    check(source.get("default.xbe") == "9f8a8a3846591b858610420bb19337ef55c9bf80def4a92891301a294c35cf2b", "XBE identity")
    check(len(source) == 3356 and sum((orig / p).stat().st_size for p in source) == 1552854460, "Xbox input inventory")
    if not args.check:
        check(not sd.exists(), "choose a fresh --name, existing output retained")
        dst.mkdir(parents=True)
        shutil.copyfile(nro, dst / "THPS4.nro")
        shutil.copyfile("thps4-settings.toml", dst / "thps4-settings.toml")
        if files:
            (dst / "shadercache").mkdir()
            for f in files:
                shutil.copyfile(f, dst / "shadercache" / f.name)
        shutil.copytree(orig, dst / "game", copy_function=shutil.copyfile)
    check([p.name for p in dst.glob("*.nro")] == ["THPS4.nro"], "SD filename")
    check(sha(nro) == sha(dst / "THPS4.nro"), "staged NRO")
    check(sha(Path("thps4-settings.toml")) == sha(dst / "thps4-settings.toml"), "settings")
    for f in files:
        check(sha(f) == sha(dst / "shadercache" / f.name), "shader copy " + f.name)
    check(manifest(dst / "game") == source, "staged game bytes")
    check(all(str(p).isascii() for p in sd.rglob("*")), "ASCII SD paths")
    print("PASS", dst, len(source), "unchanged Xbox files,", len(files)//2, "compiled shader pairs")

if __name__ == "__main__":
    main()
