"""Direct two-line stress check for each Free Skate park, including late loads."""
import os
from pathlib import Path
import re
import subprocess
import sys
import batches17
import late13
import london23
from tour11 import EXTENDED, LEVELS, SUFFIXES

ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / "work/input/Tony Hawk's Pro Skater 4"


def script(park, line):
    def tick(s):
        return int(s.split()[0])
    direct = london23.script().decode("ascii").splitlines()
    rows = [s for s in direct if tick(s) < 1790]
    rows.extend(f"{1790 + 18*i} DOWN 5" for i in range(LEVELS.index(park)))
    if line == "a":
        rows.extend(s for s in direct if tick(s) >= 1950)
    elif line == "b":
        sweep = late13.script().decode("ascii").splitlines()
        rows.extend(s for s in sweep if 1950 <= tick(s) <= 3030)
        for i in range(4):
            start = 3200 + 400*i
            turn = "LSR" if i % 2 == 0 else "LSL"
            rows.extend([f"{start} LS+A 90", f"{start+100} RT 5",
                         f"{start+125} {turn}+A 39", f"{start+175} LS+A 192"])
    else:
        raise ValueError("Use a or b")
    end = 0
    for row in rows:
        t, buttons, length = row.split()
        if int(t) < end or int(length) < 1:
            raise ValueError(row)
        end = int(t) + int(length)
    if end > 4900 or sum(" RT " in s and tick(s) > 2100 for s in rows) != 4:
        raise ValueError("Bad stress input")
    return ("\n".join(rows) + "\n").encode("ascii")


def windows(text, park, size):
    scenes = re.findall(r"open d:\\data\\pre\\(\w+)scn\.prx\b", text.lower())
    if scenes != ["skateshop", park]:
        raise ValueError("Wrong park")
    last = 0
    for suffix in SUFFIXES:
        name = park + suffix + ".prx"
        total = 0
        for m in re.finditer(r"read d:\\data\\pre\\" + re.escape(name) +
                             r" at ([0-9a-f]+): (\d+) of", text, re.I):
            if int(m[1], 16) != total or not int(m[2]):
                raise ValueError("Noncontiguous " + name)
            total += int(m[2])
            last = max(last, m.end())
        if not total or total != size(name):
            raise ValueError("Incomplete " + name)
    rows = [(int(a), int(b), int(c)) for a,b,c in re.findall(
        r"renderer: frame (\d+), (\d+) draws, (\d+) empty frames", text[last:])
            if 2100 <= int(a) <= 4800]
    if [r[0] for r in rows] != list(range(2100, 4801, 60)) or any(r[2] for r in rows):
        raise ValueError("Incomplete post-load windows")
    spans = [b[1]-a[1] for a,b in zip(rows, rows[1:])]
    if min(spans) <= 0:
        raise ValueError("Stalled rendering")
    return spans


def check(text, park, line):
    result = re.findall(r"test result: (\d+) presents", text)
    if len(result) != 1 or int(result[0]) < 4900 or re.search(r"\[(error|fatal)\]", text, re.I):
        raise ValueError("Incomplete stress run")
    for marker in ("kernel imports resolved, 0 missing", "threaded shadow pair map=256x256",
                   "THPS4: fullscreen camera 1.7778 fov 88.18", "A=255"):
        if marker not in text:
            raise ValueError(marker)
    spans = windows(text, park, lambda f: (GAME / "data/pre" / f).stat().st_size)
    # Only line b copies the early-turn sweep, and only its first park.
    # The fully enclosed 2400-3000 interval can have all disjoint lists.
    frames, _, _, _ = batches17.check(text, int(result[0]), sweep=line == "b",
                                      sweep_samples=EXTENDED[:1])
    period = frames // 600
    for pattern in (r"verified register bytes: skipped (\d+) checked (\d+)",
                    r"verified headers: states (\d+), total (\d+), skipped (\d+)"):
        groups = re.findall(pattern, text)
        if len(groups) < period or any(min(map(int, g)) <= 0 for g in groups):
            raise ValueError("Missing resource audit")
        for group in groups:
            if len(group) == 3:
                n, total, skipped = map(int, group)
                if not skipped < total <= 26*n:
                    raise ValueError("Impossible header counts")
    reuse = re.findall(r"static vertices (\d+) KiB reused, indices (\d+) KiB reused, (\d+) KiB stored", text)
    if len(reuse) < period or any(not sum(map(int, col)) for col in zip(*reuse)):
        raise ValueError("Missing geometry audit")
    print("PASS", park, result[0], "presents, 2700 scripted frames, peak calls/60",
          max(spans), "mixer underrun reports", text.count("ran dry"))


def run(tag, park, line):
    if not re.fullmatch("[a-zA-Z0-9_-]+", tag):
        raise ValueError(tag)
    pad = script(park, line)
    d = ROOT / "logs" / tag
    d.mkdir()
    (d/"pad.txt").write_bytes(pad)
    env = dict(os.environ, CAP="0", REF="0", SCRIPT=str(d/"pad.txt"), THPS_FRAME_TARGET="4900",
               THPS_VERIFY_STATE="1", THPS_VERIFY_STATIC="1", THPS_VERIFY_QUADS="1",
               THPS_VERIFY_REVERT="1", THPS_VERIFY_SHADOWS="1", THPS_ALL_DRAWS="1")
    env.pop("THPS_STANDARD", None)
    with (d/"console.txt").open("xb") as out:
        subprocess.run([ROOT/"build/smoke/smoke.exe", GAME, "420"], cwd=d, env=env,
                       stdout=out, stderr=subprocess.STDOUT, timeout=450, check=True)
    check((d/"console.txt").read_text("utf-8", "replace"), park, line)


def self_test():
    assert len({script(p, line) for p in LEVELS for line in ("a","b")}) == 18
    for park in LEVELS:
        intro = ["open d:\\data\\pre\\"+s+"scn.prx" for s in ("skateshop",park)]
        reads = ["read d:\\data\\pre\\"+park+s+".prx at 0: 12 of 12" for s in SUFFIXES]
        rows = [f"renderer: frame {f}, {f*100} draws, 0 empty frames" for f in range(2100,4801,60)]
        def verify(lines):
            return windows("\n".join(intro + lines), park, lambda _: 12)
        assert verify(reads + rows) == [6000]*45
        for bad in (reads[:-1]+rows, reads+rows[1:], reads+rows[:-1]+[rows[-2]],
                    reads+rows[:-1]+[rows[-1].replace("0 empty","1 empty")],
                    *[reads[:i]+reads[i+1:]+rows[:2]+[reads[i]]+rows[2:] for i in range(4)]):
            try:
                verify(bad)
            except ValueError:
                continue
            raise AssertionError("Accepted incomplete or late park")
    print("PASS 18 inputs, post-load windows, missing and delayed archive controls")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        self_test()
    else:
        run(*sys.argv[1:])
