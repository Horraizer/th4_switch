"""Import one cumulative devkitA64 16.1 guest snapshot in a clean directory."""
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

UNITS = {"x86_func_mapping.gcda"} | {f"x86_recomp.{i}.gcda" for i in range(125)}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unpack(data, identity, units):
    require(data[:72] == b"T4PGO19\n" + identity.encode("ascii"), "Wrong guest build")
    h = 2166136261
    for x in memoryview(data)[:-4]:
        h = ((h ^ x) * 16777619) & 0xffffffff
    require(data[-4:] == struct.pack("<I", h), "Damaged session")
    stream = data[72:-4]
    seen = set()
    i = 0
    active = False

    def take(n):
        nonlocal i
        require(0 <= n <= len(stream)-i, "Truncated session")
        i += n
        return stream[i-n:i]

    def word():
        return struct.unpack("<i", take(4))[0]

    while i < len(stream):
        require(take(8) == b"nfcg*16B", "Unexpected gcfn")
        name = take(word())
        require(name.endswith(b"\0"), "Bad unit name")
        leaf = name[:-1].decode("ascii")
        require(leaf in units and leaf not in seen, "Unknown or repeated unit")
        seen.add(leaf)
        require(take(8) == b"adcg*16B", "Unexpected gcda")
        take(8)
        while (tag := word()):
            require(tag == 0x1000000, "Expected function")
            size = word()
            if not size:
                continue
            require(size == 12, "Invalid function")
            take(12)
            require(word() == 0x1a10000, "Expected arcs")
            n = word()
            require(n % 8 == 0 and abs(n) <= 64 << 20, "Invalid arc length")
            if n > 0:
                active |= any(take(n))
    require(seen == units and active, "Incomplete or empty guest session")
    return stream


def convert(tool, src, identity, session, dst, verify=False, units=UNITS):
    require(src.suffix == ".pgo" and 76 < src.stat().st_size <= 128 << 20, "Invalid snapshot")
    data = src.read_bytes()
    require(digest(data) == session, "Session changed")
    stream = unpack(data, identity, units)
    version = subprocess.check_output([tool, "--version"]).splitlines()[0]
    require(b"devkitA64" in version and b"16.1.0" in version,
            "Use devkitA64 16.1.0 gcov-tool")
    with tempfile.TemporaryDirectory(prefix="th4-pgo19-") as tmp:
        out = Path(tmp)
        (out / "raw.stream").write_bytes(stream)
        p = subprocess.run([tool, "merge-stream", "raw.stream"], cwd=out,
                           capture_output=True, check=True)
        require(not p.stderr and not p.stdout, "gcov-tool diagnostics: " + repr(p.stderr[:300]))
        require({f.name for f in out.glob("*.gcda")} == units, "Missing converted data")
        require(not ({f.name for f in dst.glob("*.gcda")} - units), "Stray profiles")
        dst.mkdir(parents=True, exist_ok=True)
        for leaf in sorted(units):
            content = (out / leaf).read_bytes()
            require(len(content) >= 36 and content[:8] == b"adcg*16B", "Bad conversion")
            path = dst / leaf
            if not verify and (not path.exists() or path.read_bytes() != content):
                pending = path.with_suffix(".gcda.pending")
                pending.write_bytes(content)
                pending.replace(path)
            require(path.read_bytes() == content, "Stale profile " + leaf)
    print("Verified", len(units), "PGO units", session)


if __name__ == "__main__":
    _, tool, src, identity, session, dst, *rest = sys.argv
    require(rest in ([], ["--verify"]), "Unexpected arguments")
    convert(Path(tool), Path(src), identity, session, Path(dst), bool(rest))
