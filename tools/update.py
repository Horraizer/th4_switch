"""Create or verify a local update ZIP without copying retail or save data."""
import argparse
import os
from pathlib import Path
import re
import struct
import zipfile
from stage import cache_files, check, verify_nro


def assets(nro):
    data = nro.read_bytes()
    check(data[16:20] == b"NRO0", "NRO header")
    end, = struct.unpack_from("<I", data, 24)
    check(0x80 < end < len(data) and data[end:end+4] == b"ASET", "NRO assets")
    out = []
    for i in (8, 24):
        offset, size = struct.unpack_from("<QQ", data, end + i)
        check(size > 0 and end + offset + size <= len(data), "asset bounds")
        out.append(data[end+offset:end+offset+size])
    return out


def verify_forwarder(nro, shortcut):
    image, _ = assets(nro)
    icon, nacp = assets(shortcut)
    check(icon == image and icon.startswith(b"\xff\xd8"), "matching local JPEG icons")
    check(len(nacp) == 0x4000 and nacp.startswith(b"THPS4 - Launch\0") and
          nacp[0x3060:].startswith(b"0.7.1\0"), "shortcut NACP")
    payload = shortcut.read_bytes()
    check(b"sdmc:/switch/thps4-nx/THPS4.nro\0" in payload and
          b"THPS4: shadow pass recorded" not in payload, "hbmenu shortcut target")
    print("PASS hbmenu shortcut and icon")


def main():
    os.chdir(Path(__file__).resolve().parents[1])
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    check(re.fullmatch("[A-Za-z0-9_-]+", args.name), "unsafe name")
    nro = Path("build/nx/thps4.nro")
    verify_nro(nro)
    verify_forwarder(nro, Path("build/nx/thps4_forwarder.nro"))
    files = {"THPS4.nro": nro, "thps4-settings.toml": Path("thps4-settings.toml")}
    if args.cache:
        files.update(("shadercache/" + f.name, f) for f in cache_files(args.cache))
    prefix = "switch/thps4-nx/"
    archive = Path("out") / (args.name + ".zip")
    if not args.check:
        archive.parent.mkdir(exist_ok=True)
        with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as z:
            for name, f in files.items():
                z.write(f, prefix + name)
    with zipfile.ZipFile(archive) as z:
        check(z.namelist() == [prefix + name for name in files], "update inventory")
        for name, f in files.items():
            check(z.read(prefix + name) == f.read_bytes(), "update bytes " + name)
    print("PASS", archive, len(files), "files, game and hdd excluded")


if __name__ == "__main__":
    main()
