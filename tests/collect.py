"""Collect unique source-hashed shader samples from a set of completed runs."""
import os
import re
from pathlib import Path
import subprocess
import sys
os.chdir(Path(__file__).resolve().parents[1])
prefix = Path("logs") / sys.argv[1]
folder = prefix / "hlsl"
folder.mkdir(parents=True)
bins = prefix / "shadercache"
for tag in sys.argv[2:]:
    run = Path("logs") / tag
    log = (run / "console.txt").read_text(encoding="utf-8", errors="replace")
    hit = re.search(r"test result: (\d+) presents",log)
    assert hit and int(hit.group(1)) > 1500 and "kernel imports resolved, 0 missing" in log
    assert "renderer: frame" in log and "[error]" not in log
    raw = list((run / "hlsl").glob("*.hlsl"))
    assert len(raw) > 15
    for f in raw:
        dst = folder / f.name
        if dst.exists():
            assert dst.read_bytes() == f.read_bytes()
        else:
            dst.write_bytes(f.read_bytes())
    print(tag, len(raw), "sampled")
with (prefix / "dksh.txt").open("wb") as result:
    subprocess.run(["build/shaders/check_dk.exe", str(folder), str(bins)], stdout=result, stderr=subprocess.STDOUT, check=True)
line = (prefix / "dksh.txt").read_text().splitlines()[-1]
print(line)
assert line.endswith("failed 0")
assert len(list(folder.glob("*.hlsl"))) == len(list(bins.glob("*.dk2"))) == len(list(bins.glob("*.spv")))
