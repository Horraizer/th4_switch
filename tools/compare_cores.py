"""Compare matching 10-second console windows with placement enabled and disabled."""
import argparse
from pathlib import Path
import re


def require(value, why):
    if not value:
        raise ValueError(why)
    return value


def observe(text, pinned, start, stop):
    ident, = re.findall(r"cpu19: build ([a-f0-9]{40})\b", text)
    mode, = re.findall(r"cpu19: core_layout=(\d) profile=(\d)", text)
    require(mode == (str(int(pinned)), "0") and "PGO training build" not in text,
            "expected ordinary build, no profiler and indicated layout")
    settings = dict(re.findall(r"(?m)^\[ *[\d.]+\]   (\w+) = (.+)$", text))
    require(settings.pop("core_layout", "") == str(pinned).lower() and
            settings.get("fps_cap") == "60" and settings.get("gpu_draw_times") == "false",
            "expected 60 fps and normal settings log")
    masks = []
    for role, core in (("title", 1), ("render", 2), ("service", 0)):
        prefix = "threads: " + role + (" core " if pinned else " inherited core ")
        hits = re.findall(prefix + r"(-?\d+) mask ([0-9A-F]+)\b", text)
        require(hits and all(int(m, 16) for c, m in hits), "missing mask " + role)
        if pinned:
            require(all(int(c) == core and int(m, 16) == 1 << core for c, m in hits),
                    "incorrect mask " + role)
        masks.append(sorted({int(m, 16) for c, m in hits}))
    rows = []
    require("layout unavailable" not in text and "not confirmed, result" not in text,
            "layout rejected")
    # The timestamp ends a measurement. A pause between the previous
    # report and --start can still contaminate the first selected report.
    interrupted = False
    selected = False
    for stamp, msg in re.findall(r"(?m)^\[ *(\d+\.\d+)\] (.*)$", text):
        if msg.startswith(("app: out of focus", "app: back in", "app: output ", "app: console ")):
            interrupted = True
        if not msg.startswith("perf: "):
            continue
        if re.match(r"perf: [\d.]+ fps, screen ", msg):
            selected = start <= float(stamp) < stop
            require(not selected or not interrupted, "focus or display changed")
            interrupted = False
        if selected:
            require(not interrupted, "focus or display changed")
            rows.append(msg)
    blocks = []
    screen = None
    for i, row in enumerate(rows):
        m = re.fullmatch(r"perf: (\d+\.\d+) fps, screen (.+)", row)
        if not m:
            continue
        require(screen in (None, m[2]), "display changed")
        screen = m[2]
        require(i + 3 < len(rows), "incomplete window")
        pacing = require(re.fullmatch(r"perf: pacing: (\d+) of (\d+) frames over 18 ms, (\d+) over 25 ms, (\d+) over 34 ms, longest (\d+\.\d+) ms", rows[i+1]), "missing pacing")
        time = require(re.fullmatch(r"perf: ms a frame: rec (\d+\.\d+), wait [\d.]+ \([0-9./]+\), rt [\d.]+, gpu (\d+\.\d+), idle [\d.]+; (\d+) draws, \d+ waits a frame", rows[i+2]), "missing timing")
        require(", 0 shaders compiled," in rows[i+3], "compile in selected window")
        late, frames, slow, worst = map(int, pacing.groups()[:4])
        require(0 <= worst <= slow <= late <= frames and frames > 0 and int(time[3]) > 0,
                "invalid frame counts")
        blocks.append((float(m[1]), late, frames, float(time[1]), float(time[2]), int(time[3])))
    require(blocks, "no complete windows")
    return (ident, settings, screen), masks, blocks


def compare(a, b):
    require(a[0] == b[0], "different build, configuration or display")
    require(len(a[2]) == len(b[2]), "select equal window counts")
    for x, y in zip(a[2], b[2]):
        require(abs(x[5]-y[5]) <= max(x[5], y[5]) * .05, "draw counts differ by over 5%")
    if a[1] == b[1]:
        print("Same effective core masks in both runs.")
    for layout, (_, masks, rows) in zip(("pinned", "inherited"), (a, b)):
        fps, late, frames, rec, gpu, draws = map(sum, zip(*rows))
        n = len(rows)
        print(f"{layout} title/render/service masks {masks}, {n} windows, mean {fps/n:.2f} FPS,"
              f" over 18 ms {late}/{frames} ({100*late/frames:.2f}%), draws {draws/n:.0f},"
              f" rec {rec/n:.2f} ms, GPU {gpu/n:.2f} ms")
    print("Check route and stock clocks separately. Repeat in reverse order.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pinned", type=Path)
    p.add_argument("inherited", type=Path)
    p.add_argument("--start", type=float, required=True)
    p.add_argument("--stop", type=float, required=True)
    args = p.parse_args()
    try:
        compare(*(observe(log.read_text(errors="replace"), i == 0, args.start, args.stop)
                  for i, log in enumerate((args.pinned, args.inherited))))
    except (ValueError, OSError) as e:
        p.error(str(e))
