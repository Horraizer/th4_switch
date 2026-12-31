"""Check real guest archive reads and active rendering for the nine park route."""
import re

LEVELS = ("sch", "sf2", "alc", "kon", "jnk", "lon", "zoo", "cnv", "hof")
SAMPLES = tuple(2400 + 900 * i for i in range(len(LEVELS)))
EXTENDED = tuple(2400 + 1500 * i for i in range(len(LEVELS)))
SUFFIXES = ("scn", "", "ped", "col")


def check(text, size, *, extended=False):
    samples = EXTENDED if extended else SAMPLES
    end_offset = 720 if extended else 120
    text = text.lower()
    if any(token in text for token in ("[error]", "[fatal]")):
        raise ValueError("Guest reported an error")
    scenes = list(re.finditer(r"open d:\\data\\pre\\(\w+)scn\.prx\b", text))
    if [m[1] for m in scenes] != ["skateshop", *LEVELS]:
        raise ValueError("Missing or out-of-order level")
    counts = {}
    for scene, end, frame in zip(scenes[1:], [m.start() for m in scenes[2:]] + [len(text)], samples):
        level = scene[1]
        section = text[scene.start():end]
        last = 0
        for suffix in SUFFIXES:
            name = level + suffix + ".prx"
            pattern = r"read d:\\data\\pre\\" + re.escape(name) + r" at ([0-9a-f]+): (\d+) of"
            total = 0
            for r in re.finditer(pattern, section):
                if int(r[1], 16) != total or int(r[2]) == 0:
                    raise ValueError("Noncontiguous read of " + name)
                total += int(r[2])
                last = max(last, r.end())
            if not total or total != size(name):
                raise ValueError("Incomplete read of " + name)
        # Seven or seventeen 60-present intervals after load and before the pause menu.
        rows = [(int(a), int(b), int(c)) for a, b, c in
                re.findall(r"renderer: frame (\d+), (\d+) draws, (\d+) empty frames", section[last:])
                if frame - 300 <= int(a) <= frame + end_offset]
        if [r[0] for r in rows] != list(range(frame - 300, frame + end_offset + 1, 60)) or any(r[2] for r in rows):
            raise ValueError("Missing or empty frames on " + level)
        if any(x[1] >= y[1] for x, y in zip(rows, rows[1:])):
            raise ValueError("Stalled rendering on " + level)
        counts[level] = rows[-1][1] - rows[0][1]
    return counts


if __name__ == "__main__":
    lines = [r"open d:\data\pre\skateshopscn.prx"]
    for level, frame in zip(LEVELS, SAMPLES):
        lines.append(rf"open d:\data\pre\{level}scn.prx")
        for suffix in SUFFIXES:
            path = rf"read d:\data\pre\{level}{suffix}.prx"
            lines += [path + " at 0: 12 of 12", path + " at c: 5 of 5"]
        for i in range(frame - 300, frame + 121, 60):
            lines.append(f"renderer: frame {i}, {i*500} draws, 0 empty frames")
    log = "\n".join(lines)
    assert check(log, lambda p: 17) == dict.fromkeys(LEVELS, 210000)
    for a, b in (("hofscn.prx", "schscn.prx"), ("koncol.prx at c", "koncol.prx at d"),
                 ("alcped.prx at c: 5", "alcped.prx at c: 4"), ("jnk.prx at c", "other.prx at c"),
                 ("frame 9600,", "frame 9601,"), ("1080000 draws", "1050000 draws"),
                 ("0 empty", "1 empty"), ("0 empty", "[fatal] 0 empty")):
        assert a in log
        try:
            check(log.replace(a, b, 1), lambda p: 17)
        except ValueError:
            continue
        raise AssertionError("Accepted " + b)
    print("PASS nine parks, missing/incorrect reads, frame gaps, stalls, empty frames, fatal log")
