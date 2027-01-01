"""Map THPS4 millisecond samples to functions of the exact Switch binary."""
import argparse
import bisect
from collections import Counter
from pathlib import Path
import re
import shutil
import struct
import subprocess

HEADER = struct.Struct("<8s20sI")
SAMPLE = struct.Struct("<4I")


def read_capture(data):
    if len(data) <= HEADER.size or (len(data) - HEADER.size) % SAMPLE.size:
        raise ValueError("empty or partial CPU sample file")
    magic, identity, layout = HEADER.unpack_from(data)
    if magic != b"TH4CPU1\0" or identity == bytes(20) or layout > 1:
        raise ValueError("bad CPU sample header")
    last = 0
    for ms, role, pc, lr in SAMPLE.iter_unpack(data[HEADER.size:]):
        if role > 2 or (role == 2 and (pc or lr)) or ms < last or ms >= 300000:
            raise ValueError("invalid role or elapsed time")
        last = ms
    return identity.hex(), layout


def bin_output(tool, *args):
    name = "aarch64-none-elf-" + tool
    exe = shutil.which(name) or Path("C:/msys64/opt/devkitpro/devkitA64/bin", name + ".exe")
    return subprocess.check_output([exe, *args], text=True, encoding="utf-8", errors="replace")


def symbols(elf, identity):
    found = re.search(r"Build ID:\s*([0-9a-fA-F]+)", bin_output("readelf", "-n", elf))
    if not found or found[1].lower() != identity:
        raise ValueError("ELF build ID does not match this capture")
    table = {}
    stubs = {}
    for line in bin_output("nm", "-S", "-C", "--defined-only", elf).splitlines():
        m = re.match(r"^([0-9a-fA-F]+)\s+([0-9a-fA-F]+)\s+[TtWw]\s+(.+)", line)
        if m and int(m[2], 16):
            at, length = int(m[1], 16), int(m[2], 16)
            if at not in table or length > table[at][0]:
                table[at] = (length, m[3])
        # Some libnx SVC stubs have no size in nm. Keep exact PCs only.
        stub = re.match(r"^([0-9a-fA-F]+)\s+[Tt]\s+(svc[A-Z]\w*)$", line)
        if stub:
            stubs[int(stub[1], 16)] = stub[2]
    if "svcWaitSynchronization" in stubs.values():
        # This stub saves an output pointer before entering the kernel.
        asm = bin_output("objdump", "-d", "--disassemble=svcWaitSynchronization", elf)
        for pc in re.findall(r"^\s*([0-9a-fA-F]+):\s+[0-9a-fA-F]+\s+svc\s", asm, re.M):
            address = int(pc, 16)
            if stubs.get(address - 4) == "svcWaitSynchronization":
                stubs[address] = stubs[address - 4]
    if not table:
        raise ValueError("no function symbols in this ELF")
    keys = sorted(table)

    def lookup(address):
        if address == 0xffffffff:
            return "[outside NRO text]"
        if address in stubs:
            return stubs[address]
        index = bisect.bisect_right(keys, address) - 1
        if index >= 0:
            start = keys[index]
            length, name = table[start]
            if address - start < length:
                return name
        return "[unmapped]"

    return lookup


def report(data, elf, start, stop, limit, after_rt=False, before_rt=False):
    identity, layout = read_capture(data)
    lookup = symbols(elf, identity)
    counts = [Counter(), Counter()]
    if after_rt and before_rt:
        raise ValueError("select only one side of an RT press")
    samples = memoryview(data)[HEADER.size:]
    marks = [ms for ms, role, _, _ in SAMPLE.iter_unpack(samples) if role == 2]
    edges = [ms for ms in marks if start <= ms / 1000 < stop]
    for ms, role, pc, _ in SAMPLE.iter_unpack(samples):
        if role == 2 or not start <= ms / 1000 < stop:
            continue
        if after_rt or before_rt:
            i = bisect.bisect_right(marks, ms)
            if after_rt and (not i or ms - marks[i - 1] >= 350):
                continue
            if before_rt and (i == len(marks) or marks[i] - ms > 350):
                continue
        counts[role][lookup(pc)] += 1
    if not all(counts):
        raise ValueError("expected title and render samples in the selected interval")
    print(f"build {identity} core_layout={layout} window [{start:g}, {stop:g}) s")
    print("RT presses (ms):", *edges)
    if after_rt:
        print("Only samples in [RT, RT + 350 ms)")
    if before_rt:
        print("Only samples in [RT - 350 ms, RT)")
    for role, thread in enumerate(("title", "render")):
        total = sum(counts[role].values())
        print(f"{thread} {total} wall-time samples (including waits)")
        for name, n in counts[role].most_common(limit):
            print(f"{100 * n / total:6.2f}% {n:7d} {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--elf", type=Path, default=Path(__file__).resolve().parents[1] / "build/nx/thps4.elf")
    parser.add_argument("--start", type=float, default=0)
    parser.add_argument("--stop", type=float, default=300)
    window = parser.add_mutually_exclusive_group()
    window.add_argument("--before-rt", action="store_true")
    window.add_argument("--after-rt", action="store_true")
    parser.add_argument("--top", type=int, default=20)
    args = parser.parse_args()
    if not 0 <= args.start < args.stop <= 300 or args.top < 1:
        parser.error("use a positive limit and a window within [0,300] seconds")
    try:
        report(args.capture.read_bytes(), args.elf, args.start, args.stop, args.top, args.after_rt, args.before_rt)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
