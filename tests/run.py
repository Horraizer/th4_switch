"""Silent Windows headless test. A frame count is not a Switch performance measurement."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys

os.chdir(Path(__file__).resolve().parents[1])
os.environ["PATH"] = "C:/Strawberry/c/bin;" + os.environ["PATH"]
p = argparse.ArgumentParser()
p.add_argument("tag")
p.add_argument("--reference", action="store_true")
p.add_argument("--standard", action="store_true", help="Use the original 4:3 camera")
p.add_argument("--quick", action="store_true")
p.add_argument("--sweep", action="store_true", help="Take the early-turn route through all nine parks")
p.add_argument("--extended", action="store_true", help="Longer nine-park route with alternate turns")
p.add_argument("--all-levels", action="store_true", help="Play a single continuous nine-level route")
p.add_argument("--san-francisco", action="store_true", help="Take the city route on a fresh profile")
p.add_argument("--verify-state", action="store_true", help="Verify threaded resources before every draw and clear")
p.add_argument("--verify-quads", action="store_true", help="Compare full threaded quad and triangle input to the assembled results")
p.add_argument("--verify-shadows", action="store_true", help="Check the projected shadow on the selected route")
p.add_argument("--revert-tour", action="store_true", help="Trigger Switch/Revert while moving through all parks")
args = p.parse_args()
if args.revert_tour:
    if args.sweep or args.extended or args.reference:
        p.error("Use --revert-tour on its own with the threaded backend")
    args.extended = True
    os.environ["THPS_VERIFY_REVERT"] = "1"
    os.environ.pop("THPS_REFERENCE_REVERT", None)
if args.sweep:
    if args.extended:
        p.error("Choose either --sweep or --extended")
    args.extended = True
if args.extended:
    if args.all_levels:
        p.error("Choose either --extended or --all-levels")
    args.all_levels = True
if args.all_levels and (args.quick or args.san_francisco):
    p.error("Use one route per run")
if args.quick and args.san_francisco:
    p.error("The city route needs a full run")
if args.verify_state:
    if args.reference or args.quick:
        p.error("Full threaded run required for --verify-state")
    os.environ["THPS_VERIFY_STATE"] = "1"
    os.environ["THPS_VERIFY_STATIC"] = "1"
if args.verify_shadows:
    if args.quick:
        p.error("Full run required for --verify-shadows")
    os.environ["THPS_VERIFY_SHADOWS"] = "1"
if args.verify_quads:
    if args.reference or args.quick:
        p.error("Full threaded run required for --verify-quads")
    os.environ["THPS_VERIFY_QUADS"] = "1"
if not re.fullmatch("[A-Za-z0-9_-]+", args.tag):
    raise SystemExit("Set a new ASCII run name")
folder = (Path("logs") / args.tag).resolve()
folder.mkdir()
level = "sf2" if args.san_francisco else "sch"
script = Path("tests/tour11.txt" if args.all_levels else "tests/san_francisco.txt" if args.san_francisco else "tests/college.txt").read_bytes()
if args.revert_tour:
    import tour16
    script = tour16.script()
elif args.sweep:
    import late13
    script = late13.script()
elif args.extended:
    import long12
    script = long12.script()
(folder / "pad.txt").write_bytes(script)
env = dict(os.environ, CAP="0", REF=("240" if args.verify_shadows else "480") if args.reference else "0", SCRIPT=str(folder / "pad.txt"))
if args.standard:
    env["THPS_STANDARD"] = "1"
else:
    env.pop("THPS_STANDARD", None)
runtime = 30 if args.quick else 180
frames = 90 if args.quick else (3410 if args.san_francisco else 1960)
samples = (2400, 2880, 3360) if args.san_francisco else (480, 960, 1440)
if args.all_levels:
    import tour11
    runtime, frames, samples = 420, 9800, tour11.SAMPLES
    if args.extended:
        runtime, frames = 600, 15200
        samples = tour11.EXTENDED
    if args.reference:
        env["REF"] = "300"
    else:
        env["THPS_ALL_DRAWS"] = "1"
env['THPS_FRAME_TARGET'] = str(frames)
cmd = [str(Path("build/smoke/smoke.exe").resolve()), str(Path("work/input/Tony Hawk's Pro Skater 4").resolve()), str(runtime)]
with (folder / "console.txt").open("wb") as out:
    subprocess.run(cmd, env=env, cwd=folder, stdout=out, stderr=subprocess.STDOUT, timeout=runtime + 30, check=True)
text = (folder / "console.txt").read_text("utf-8", "replace")
for marker in ("boot: title 41560017", "kernel imports resolved, 0 missing", "renderer: headless 640x480", "renderer: frame 60,"):
    if marker not in text:
        sys.exit("Missing " + marker)
match = re.search("test result: ([0-9]+) presents", text)
if "[error]" in text or not match or int(match.group(1)) < frames:
    sys.exit("Unexpected result. See " + str(folder))
if not args.quick:
    expected = "1.3333 fov 72.00" if args.standard else "1.7778 fov 88.18"
    if "THPS4: fullscreen camera " + expected not in text:
        sys.exit("Missing gameplay camera " + expected)
    if "THPS4: Switch button font active" not in text:
        sys.exit("No button font replacement")
    for length in (2833, 3395, 4695, 14560, 7404, 25430, 20194):
        if f"THPS4: Switch prompt table {length}\n" not in text:
            sys.exit("Missing prompt table " + str(length))
    print("Camera", expected, "and Switch font + seven script tables verified")
    if "A=255" not in text or any(
        rf"open d:\data\pre\{level}{suffix}.prx" not in text.lower() for suffix in ("col", "scn")
    ):
        sys.exit("Input or level evidence missing for " + level)
    if args.all_levels:
        pre = Path(cmd[1]) / "data/pre"
        for name, draws in tour11.check(text, lambda f: (pre / f).stat().st_size, extended=args.extended).items():
            print(name, draws, "draws in", 1020 if args.extended else 420, "frames")
    if args.san_francisco:
        rows = [(int(a), int(b), int(c)) for a, b, c in
                re.findall(r"renderer: frame (\d+), (\d+) draws, (\d+) empty frames", text)
                if 2160 <= int(a) <= 3360]
        if len(rows) != 21 or any(c for a, b, c in rows):
            sys.exit("Missing or empty San Francisco frames")
        spans = [right[1] - left[1] for left, right in zip(rows, rows[1:])
                 if right[0] - left[0] == 60 and right[1] > left[1]]
        if len(spans) != 20 or max(spans) < 60000:
            sys.exit("San Francisco route missed the dense scene")
        print("San Francisco passed, highest draws in 60 frames", max(spans))
    if args.reference:
        for frame in samples:
            path = folder / "cap" / ("ref_%05d.tga" % frame)
            if not path.is_file() or len(set(path.read_bytes()[18:])) < 32:
                sys.exit("Missing or empty sample " + str(frame))
    elif len(list((folder / "hlsl").glob("*.hlsl"))) < 30:
        sys.exit("Insufficient samples")
if args.verify_state:
    reuse = re.findall(r"static vertices (\d+) KiB reused, indices (\d+) KiB reused, (\d+) KiB stored", text)
    if not reuse or not all(sum(map(int,column)) > 0 for column in zip(*reuse)):
        sys.exit("Missing static geometry coverage")
    print("Vertex/index reuse and replay checked for", len(reuse), "periods")
    banks = re.findall(r"verified register bytes: skipped (\d+) checked (\d+)", text)
    if not banks or not all(int(x) > 0 and int(y) > 0 for x,y in banks):
        sys.exit("Missing register bank validation")
    print("Register bytes avoided in complete audit intervals", sum(int(x) for x,y in banks))
    rows = re.findall(r"verified headers: states (\d+), total (\d+), skipped (\d+)", text)
    periods = int(match.group(1)) // 600
    if periods < 3 or len(rows) < periods:
        sys.exit("Missing header verification period")
    calls = available = saved = 0
    for row in rows[:periods]:
        n, total, skipped = map(int, row)
        if not n or not 0 < skipped < total <= n * 26:
            sys.exit("Invalid header counts")
        calls += n
        available += total
        saved += skipped
    print("Header check", periods*600, "frames,", calls, "states,", available, "headers,", saved, "skipped,", saved*32, "bytes avoided")
if args.verify_quads:
    submitted = re.findall(r"UP batches: lists (\d+), merged (\d+), ring bytes avoided (\d+)", text)
    verified = re.findall(r"verified batches: lists (\d+), calls (\d+), bytes (\d+)", text)
    periods = int(match.group(1)) // 600
    if periods < 3 or len(submitted) < periods or len(verified) < periods:
        sys.exit("Missing quad verification period")
    total = calls = volume = 0
    for i in range(periods):
        n, merged, size = map(int, submitted[i])
        # Coasting through a full revert interval can leave only disjoint
        # lists. Keep all byte/count checks, and require merges on the tour.
        minimum = 0 if args.revert_tour else 1
        if not minimum <= merged < n or size == 0 or (n, n-merged, size) != tuple(map(int, verified[i])):
            sys.exit("Quad check failed in period " + str(i+1))
        total += n
        calls += n - merged
        volume += size
    if total <= calls:
        sys.exit("No verified list merges on the route")
    print("Quad check", periods * 600, "frames,", total, "lists,", calls, "draws,", volume, "bytes")
if args.verify_shadows:
    if args.reference:
        rows = re.findall(r"shadow pixels darker=(\d+) restored=(\d+) occluded=(\d+)", text)
        if not rows:
            sys.exit("No projected shadow fragments")
        dark, restored, hidden = [sum(map(int, col)) for col in zip(*rows)]
        if not 0 < restored <= dark or not hidden:
            sys.exit("Projected depth coverage or occlusion missing")
        print("Shadow fragments", dark, "darkened,", restored, "restored,", hidden, "occluded")
    else:
        if "threaded shadow pair map=256x256 compare=206 units=-4.0 slopes=-3.0/-4.5" not in text:
            sys.exit("No paired shadow map and receiver in the render queue")
        print("Threaded shadow pair OK")
if args.revert_tour:
    tour16.check(text)
print("PASS", match.group(0), "mixer underrun reports", text.count("ran dry"))
