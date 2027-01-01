"""Check the actual startup movie draws and transition with the silent PC renderer."""
import argparse
import os
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def lit_columns(folder, frame):
    image = (folder / "cap" / f"ref_{frame:05}.tga").read_bytes()
    assert image[:3] == b"\0\0\2" and image[12:17] == b"\x80\x02\xe0\x01\x18"
    assert len(image) == 18 + 640 * 480 * 3
    return [x for x in range(640)
            if any(any(image[18 + x * 3 + c::640 * 3]) for c in range(3))]


def check(folder, game, wide):
    folder.mkdir()
    env = dict(os.environ, THPS_FRAME_TARGET="145", CAP="10", REF="10",
               SCRIPT=str(ROOT / "tests/college.txt"))
    env["PATH"] = "C:/Strawberry/c/bin;" + env["PATH"]
    if wide:
        env.pop("THPS_STANDARD", None)
    else:
        env["THPS_STANDARD"] = "1"
    with (folder / "console.txt").open("xb") as out:
        subprocess.run([ROOT / "build/smoke/smoke.exe", game, "60"], cwd=folder,
                       env=env, stdout=out, stderr=subprocess.STDOUT, timeout=75, check=True)
    text = (folder / "console.txt").read_text(errors="replace")
    assert "[error]" not in text and f"widescreen={int(wide)}" in text
    assert int(re.search(r"test result: (\d+) presents", text)[1]) >= 145
    opened = re.findall(r"open d:\\data\\movies\\bik\\(\w+)\.bik", text.lower())
    assert opened == ["atvi", "nslogo", "intro"], opened
    camera = "1.7778 fov 75.18" if wide else "1.3333 fov 60.00"
    assert "fullscreen camera " + camera in text

    def draws(frame):
        return (folder / "cap" / f"draws_{frame:05}.txt").read_text()

    edge = "80(42A00000)" if wide else "0(00000000)"
    for frame in (10, 30, 70):
        draw = draws(frame)
        assert draw.startswith("DRAW prim=6 n=4 vs=144 ") and "tex 640x480 fmt 1E " in draw
        assert f"v0 stride 28: {edge} 0(00000000)" in draw
    expected = list(range(80, 560) if wide else range(640))
    lit = 0
    for frame in (20, 30, 40, 50):
        columns = lit_columns(folder, frame)
        if columns:
            assert columns == expected, (folder, frame, min(columns), max(columns))
            lit += 1
    assert lit, "No visible logo"
    assert any(draws(f).count("DRAW ") > 1 and lit_columns(folder, f) == list(range(640))
               for f in range(110, 141, 10)), "No full-width scene after intro"
    print("PASS", folder.name, "three movies,", lit, "lit logo frames, camera", camera)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tag")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.tag):
        parser.error("Use a new ASCII test name")
    game, = (p.parent for p in (ROOT / "work/input").glob("*/default.xbe"))
    dest = ROOT / "logs" / args.tag
    dest.mkdir(parents=True)
    check(dest / "wide", game, True)
    check(dest / "standard", game, False)
