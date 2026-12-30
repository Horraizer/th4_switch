"""Run the Switch executable selector via the silent host harness."""
from pathlib import Path
import os
import subprocess
import sys

os.chdir(Path(__file__).resolve().parents[1])
path = Path("logs") / sys.argv[1]
path.mkdir()
src = next(Path("work/input").glob("*/default.xbe")).read_bytes()
for case in ("valid", "modified", "truncated", "missing"):
    run = path / case
    (run / "game").mkdir(parents=True)
    if case != "missing":
        data = bytearray(src)
        if case == "modified":
            data[-1] ^= 1
        if case == "truncated":
            data = data[:4096]
        (run / "game/default.xbe").write_bytes(data)
    cmd = [str(Path("build/smoke/smoke.exe").resolve()), "--check-game", "0"]
    r = subprocess.run(cmd, cwd=run, stderr=subprocess.STDOUT, stdout=subprocess.PIPE, timeout=10)
    (run / "result.txt").write_bytes(r.stdout)
    accepted = case == "valid"
    marker = b"FindGame 1 size 1904640" if accepted else b"FindGame 0 size 0"
    if marker not in r.stdout or r.returncode != (0 if accepted else 4):
        print(r.returncode, r.stdout[-600:])
        raise SystemExit("Unexpected detection: " + case)
    print("PASS", case, marker.decode())
