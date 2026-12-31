"""Compare control, original GPU synchronization and projected scratch retirement."""
from pathlib import Path
import os, re, subprocess, sys
import late13

os.chdir(Path(__file__).resolve().parents[1])
if (len(sys.argv) not in (2, 3) or not re.fullmatch("[A-Za-z0-9_-]+", sys.argv[1])
        or sys.argv[2:] not in ([], ["--san-francisco"])):
    raise SystemExit("Set a new ASCII run name and optionally --san-francisco")
city = len(sys.argv) == 3
folder = Path("logs", sys.argv[1]).resolve()
folder.mkdir()
route = Path("tests/san_francisco.txt").read_bytes() if city else late13.script()
prefix = [l for l in route.decode("ascii").splitlines() if int(l.split()[0]) < 2040]
smoke = Path("build/smoke/smoke.exe").resolve()
root = Path("work/input/Tony Hawk's Pro Skater 4").resolve()
start = 2100 if city else 2190
level = "sf2" if city else "sch"
for mode in ("revert", "control", "reference"):
    d = folder / mode
    d.mkdir()
    pad = prefix + ([f"{start} RT 4"] if mode != "control" else [])
    (d / "pad.txt").write_bytes(("\n".join(pad) + "\n").encode("ascii"))
    env = dict(os.environ, THPS_FRAME_TARGET="2370", CAP="0", REF="0",
               SCRIPT=str(d / "pad.txt"), THPS_VERIFY_REVERT="1", THPS_VERIFY_STATIC="1")
    env.pop("THPS_REFERENCE_REVERT", None)
    if mode == "reference":
        env["THPS_REFERENCE_REVERT"] = "1"
    with (d / "console.txt").open("wb") as out:
        subprocess.run([smoke, root, "240"], env=env, cwd=d, stdout=out,
                       stderr=subprocess.STDOUT, check=True, timeout=265)
    text = (d / "console.txt").read_text("utf-8", errors="replace")
    assert "kernel imports resolved, 0 missing" in text and "[error]" not in text
    assert rf"open D:\data\pre\{level}scn.prx" in text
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
    burst = [(f,w,e) for f,w,e in events if start-10 <= f < start+70]
    scratch = [(int(f),int(s),int(k)) for f,s,k in re.findall(
        r"verified projection frame (\d+): (\d+) saved (\d+) retained", text)
        if start-10 <= int(f) < start+70]
    waits = sum(w for _,w,_ in burst)
    repeats = sum(e for _,_,e in burst)
    print(level, mode, len(burst), "frames with idle requests,", waits, "waits,", repeats,
          "empty repeats,", sum(s for _,s,_ in scratch), "scratch skips", flush=True)
    if mode == "reference":
        assert len(burst)>=8 and repeats>waits>0, burst
        assert all(f>=start and w==1 and (city or e>0) for f,w,e in burst), burst
        assert [(f,0,w+e) for f,w,e in burst] == scratch
    elif mode == "revert":
        assert not burst, burst
        assert len(scratch)>=8 and all(f>=start and s>0 and k==0 for f,s,k in scratch), scratch
    else:
        assert not burst and not scratch, (burst,scratch)
print("PASS",level,"Switch/Revert, draw progress, reference idle collapse and scratch release")
