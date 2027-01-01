"""Check all final guest entry addresses, weak fallbacks and strong overrides."""
from pathlib import Path
import os
import re
import struct
import sys

os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, "tools")
import cpu_report

elf = "build/nx/thps4.elf"
nro = bytearray(Path("build/nx/thps4.nro").read_bytes())
assert nro[16:20] == b"NRO0"
assert nro[64:84].hex() == re.search(r"Build ID:\s*([0-9a-f]+)",
                                     cpu_report.bin_output("readelf", "-n", elf))[1]
nm = cpu_report.bin_output("nm", "-S", "--defined-only", elf)
syms = {}
for at, size, kind, name in re.findall(r"^([a-f0-9]+) ([a-f0-9]+) ([TWtD]) (\S+)$", nm, re.M):
    if name == "X86FuncMappings" or re.fullmatch(r"(?:__imp__)?sub_[0-9A-F]{8}", name):
        assert name not in syms
        syms[name] = int(at, 16), int(size, 16), kind

template = Path("work/packed21/x86_func_mapping.cpp").read_text("ascii")
entries = re.findall(r"\{0x([0-9A-Fa-f]+)u, (sub_[0-9A-F]{8})\}", template)
start, length, _ = syms["X86FuncMappings"]
assert len(entries) == len(set(n for _, n in entries)) == 8950
assert length == 16 * (len(entries) + 1)
assert {n for n in syms if n.startswith("sub_")} == {n for _, n in entries}


def check():
    weak = strong = 0
    addresses = set()
    for i, (va, name) in enumerate(entries):
        key, address = struct.unpack_from("<I4xQ", nro, start + i*16)
        pos, length, kind = syms[name]
        assert key == int(va, 16) == int(name[4:], 16)
        assert address == pos and pos > 0 and length > 0
        assert address not in addresses
        addresses.add(address)
        if kind == "W":
            assert syms["__imp__" + name][:2] == (pos, length)
            weak += 1
        else:
            assert kind == "T"
            assert "__imp__" + name not in syms or pos != syms["__imp__" + name][0]
            strong += 1
    assert (weak, strong) == (8775, 175)
    assert struct.unpack_from("<I4xQ", nro, start + len(entries)*16) == (0, 0)


def reject():
    try:
        check()
    except AssertionError:
        return
    raise AssertionError("guest table corruption went undetected")


check()
for at in (start, start + 8, start + length - 8):
    nro[at] ^= 4
    reject()
    nro[at] ^= 4
for kind in ("W", "T"):
    name = next(n for _, n in entries if syms[n][2] == kind)
    private = "__imp__" + name
    saved = syms.get(private)
    syms[private] = (syms[name][0] + (4 if kind == "W" else 0), syms[name][1], "T")
    reject()
    if saved is None:
        del syms[private]
    else:
        syms[private] = saved
check()
print("PASS real NRO dispatch: 8950 distinct entries, 8775 direct aliases, 175 overrides, 5 rejects")
