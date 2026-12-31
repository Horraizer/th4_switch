"""Take a straight College line, once with a single right trigger press."""
from pathlib import Path
import os, re, subprocess, sys
import late13

os.chdir(Path(__file__).resolve().parents[1])
if len(sys.argv) != 2 or not re.fullmatch("[A-Za-z0-9_-]+", sys.argv[1]):
    raise SystemExit("Set a new ASCII run name")
folder = Path("logs", sys.argv[1]).resolve()
folder.mkdir()
prefix = [l for l in late13.script().decode("ascii").splitlines() if int(l.split()[0]) < 2040]
smoke = Path("build/smoke/smoke.exe").resolve()
root = Path("work/input/Tony Hawk's Pro Skater 4").resolve()
for trigger in (False, True):
    d = folder / ("revert" if trigger else "control")
    d.mkdir()
    pad = prefix + (["2190 RT 4"] if trigger else [])
    (d / "pad.txt").write_bytes(("\n".join(pad) + "\n").encode("ascii"))
    env = dict(os.environ, THPS_FRAME_TARGET="2370", CAP="0", REF="0",
               SCRIPT=str(d / "pad.txt"), THPS_VERIFY_REVERT="1", THPS_VERIFY_STATIC="1")
    with (d / "console.txt").open("wb") as out:
        subprocess.run([smoke, root, "240"], env=env, cwd=d, stdout=out,
                       stderr=subprocess.STDOUT, check=True, timeout=265)
    text = (d / "console.txt").read_text("utf-8", errors="replace")
    assert "kernel imports resolved, 0 missing" in text and "[error]" not in text
    assert r"open D:\data\pre\schscn.prx" in text
    assert int(re.search(r"test result: (\d+) presents", text)[1]) >= 2370
    frames = [(int(a), int(b), int(c)) for a,b,c in
              re.findall(r"renderer: frame (\d+), (\d+) draws, (\d+) empty frames", text)
              if 2100 <= int(a) <= 2340]
    assert [a for a,_,_ in frames] == list(range(2100,2341,60))
    assert all(not c for _,_,c in frames)
    assert all(y[1]>x[1] for x,y in zip(frames,frames[1:]))
    events = [tuple(map(int,r)) for r in re.findall(
        r"verified idle frame (\d+): (\d+) waits (\d+) empty", text)]
    assert events, "Enable the threaded idle audit"
    burst = [(f,w,e) for f,w,e in events if 2180<=f<2260]
    waits = sum(w for _,w,_ in burst)
    repeats = sum(e for _,_,e in burst)
    print(d.name, len(burst), "frames with idle requests,", waits, "waits,", repeats, "empty repeats")
    if trigger:
        assert len(burst)>=8 and repeats>waits>0, burst
        assert all(f>=2190 and w==1 and e>0 for f,w,e in burst), burst
    else:
        assert not burst, burst
print("PASS College Switch/Revert, draw progress and repeated idle collapse")
