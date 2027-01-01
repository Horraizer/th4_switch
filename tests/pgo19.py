"""Small devkitA64 probe. No title, device or full build required."""
from pathlib import Path
import os
import struct
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import pgo19 as pg

sdk = Path("C:/msys64/opt/devkitpro")
os.environ["DEVKITPRO"] = sdk.as_posix()
prefix = (sdk / "devkitA64/bin/aarch64-none-elf-").as_posix()
cc = prefix + "g++.exe"
tool = prefix + "gcov-tool.exe"
identity = "a" * 64
flags = "-std=c++20 -O2 -fPIC -ffunction-sections -fdata-sections -ffp-contract=off -fno-fast-math".split()
gen = "-fprofile-arcs -fno-profile-values -fprofile-update=atomic -fprofile-info-section=gcov_info".split()
use = "-fbranch-probabilities -fno-profile-values -fprofile-partial-training -fprofile-correction -Werror=missing-profile -Werror=coverage-mismatch".split()


def run(*args):
    return subprocess.check_output(args, cwd=t, stderr=subprocess.STDOUT)


def section(name):
    run(prefix+"objcopy.exe", "--dump-section", name+"=sec", "x.o", "copy.o")
    return (t/"sec").read_bytes()


def snapshot(names):
    b = b"T4PGO19\n" + identity.encode()
    for n in names:
        leaf = n.encode() + b"\0"
        b += b"nfcg*16B" + struct.pack("<I", len(leaf)) + leaf + data
    h = 2166136261
    for x in b:
        h = ((h ^ x) * 16777619) & 0xffffffff
    return b + struct.pack("<I", h)


def reject(fn):
    try:
        fn()
    except (ValueError, subprocess.CalledProcessError):
        return
    raise AssertionError("Unexpected acceptance")


units = {p.stem+".gcda" for p in (root/"work/generated").glob("x86*.cpp")
         if "X86_FUNC(" in p.read_text("ascii")}
assert units == pg.UNITS
with tempfile.TemporaryDirectory(prefix="th4-probe19-") as tmp:
    t = Path(tmp)
    (t/"x.cpp").write_text('extern "C" float foo(float a){return a>0?a+1:0;}\n', "ascii")
    obj = ["-c", "x.cpp", "-o", "x.o"]
    run(cc, *flags, *gen, *obj)
    meta = section(".data.rel..LPBX0")
    func = section(".data.rel.local.__gcov_.foo")
    assert meta[:4] == b"*16B" and func[24] == 2
    data = (b"adcg*16B" + meta[16:24] + struct.pack("<II", 0x1000000, 12)
            + func[8:20] + struct.pack("<IIQQI", 0x1a10000, 16, 12, 5, 0))
    stream = snapshot(["x.gcda"])
    for bad in (stream[:-1], stream[:85]+b"x"+stream[86:], snapshot([]),
                snapshot(["../x.gcda"]), snapshot(["x.gcda"]*2)):
        reject(lambda: pg.unpack(bad, identity, {"x.gcda"}))
    reject(lambda: pg.unpack(stream, "b"*64, {"x.gcda"}))
    assert pg.unpack(snapshot(sorted(units)), identity, units)
    src = t/"one.pgo"
    src.write_bytes(stream)
    args = [tool, src, identity, pg.digest(stream), t]
    reject(lambda: run(cc, *flags, *use, *obj))
    pg.convert(*args, units={"x.gcda"})
    pg.convert(*args, verify=True, units={"x.gcda"})
    opt = run(cc, *flags, *use, "-Q", "--help=optimizers", *obj).decode("ascii")
    for key, value in [("-ffp-contract=", "off"), ("-fsigned-zeros", "[enabled]"),
                       ("-funsafe-math-optimizations", "[disabled]"),
                       ("-fbranch-probabilities", "[enabled]")]:
        assert any(key in l and value in l for l in opt.splitlines())
    (t/"x.gcda").write_bytes(b"stale")
    reject(lambda: pg.convert(*args, verify=True, units={"x.gcda"}))
    pg.convert(*args, units={"x.gcda"})
    (t/"x.cpp").write_text('extern "C" float foo(float a){if(a<0)return 2;return a>0?a+1:0;}\n', "ascii")
    reject(lambda: run(cc, *flags, *use, *obj))
    print("PASS PGO19 devkit arc generation, conversion, use, flags and rejection gates")
