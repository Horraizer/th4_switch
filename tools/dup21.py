"""Read-only duplicate census for the active Switch translation units."""
import argparse
import re
import subprocess
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GEN = ROOT / "work/packed21"
FLAGS = "-std=gnu++20 -O2 -w -fno-strict-aliasing -fsigned-char -ffp-contract=off -fomit-frame-pointer -fno-math-errno"
BODY = re.compile(r'^extern "C" void __imp__sub_([A-F0-9]{8})\(X86Context& __restrict ctx, uint8_t\* base\) \{\n(.*?)^\}\n',
                  re.MULTILINE | re.DOTALL)


def compiler():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cxx", nargs="?", default="aarch64-none-elf-g++")
    return [parser.parse_args().cxx, "-D__SWITCH__", "-march=armv8-a+crc+crypto",
            "-mtune=cortex-a57", "-DNDEBUG", "-fPIC", "-include", "tools/guest21.h",
            "-Iwork/runtime", "-Iwork/generated", *FLAGS.split()]


def census(cmd):
    expected = {}
    for va, name in re.findall(r"\{0x([0-9A-Fa-f]+)u, sub_([0-9A-F]{8})\}",
                               (GEN / "x86_func_mapping.cpp").read_text("ascii")):
        if int(va, 16) != int(name, 16) or name in expected:
            raise ValueError("Unexpected guest mapping")
        expected[name] = None
    groups = defaultdict(list)
    seen = set()
    empty = []
    for unit in range(128):
        path = GEN / f"x86_recomp.{unit}.cpp"
        text = subprocess.check_output([*cmd, "-E", "-P", str(path)], cwd=ROOT).decode("ascii").replace("\r", "")
        entries = BODY.findall(text)
        if text.count('extern "C" void __imp__sub_') != len(entries):
            raise ValueError(f"Review function spelling in unit {unit}")
        if not entries:
            empty.append(unit)
        for name, body in entries:
            if name in seen:
                raise ValueError("Repeated name " + name)
            seen.add(name)
            groups[body].append((unit, name))
    if not seen or seen != expected.keys():
        raise ValueError("Mapping and translated entries differ")
    same = defaultdict(list)
    for body, rows in groups.items():
        for unit, name in rows:
            same[unit, body].append(name)
    global_dups = [v for v in groups.values() if len(v) > 1]
    local = [(i, v) for (i, body), v in same.items() if len(v) > 1]
    print("Units 128, empty", empty, "mapped", len(seen))
    print("Global groups", len(global_dups), "extra", sum(len(v)-1 for v in global_dups))
    print("Local groups", len(local), "extra", sum(len(v)-1 for i, v in local))
    return local


if __name__ == "__main__":
    for i, names in census(compiler()):
        print(i, *names)
