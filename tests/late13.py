"""A third run through all parks with early turns and alternating carving lines."""
from pathlib import Path


def script():
    import long12
    short = long12.script().decode("ascii").splitlines()
    lines = [s for s in short if int(s.split()[0]) < 1950]
    for i, turn in enumerate((24, -19, -35, 12, -15, -26, 21, 18, -29)):
        start = 1950 + 1500 * i
        def press(n, b, length=5):
            lines.append(f"{start+n} {b} {length}")
        first, second = ("LSR", "LSL") if turn > 0 else ("LSL", "LSR")
        press(0, "A")
        press(125, "LS+A", 83)
        press(210, first + "+A", abs(turn))
        press(248, "LS+A", 172)
        press(423, "LS+X", 15)
        press(445, second, 28)
        press(475, "LS+A", 162)
        press(640, "LS+Y", 24)
        press(670, "LS+A", 185)
        press(860, second + "+A", 32)
        press(898, "LS+A", 132)
        press(1035, first, 40)
        press(1080, "LS+A", 142)
        if i < 8:
            lines.extend(s for s in short if 1262 <= int(s.split()[0]) - start < 1500)
    return ("\n".join(lines) + "\n").encode("ascii")


if __name__ == "__main__":
    import long12
    import tour11
    pad = script().decode("ascii").splitlines()
    original = long12.script().decode("ascii").splitlines()
    end = 0
    for row in pad:
        tick, keys, length = row.split()
        assert int(tick) >= end and int(length) > 0
        end = int(tick) + int(length)
        assert set(keys.split("+")) <= set("UP DOWN LEFT RIGHT START A B X Y LT RT LS LSR LSL".split())
    for frame in tour11.EXTENDED:
        start = frame-450
        def segment(rows, a, b):
            return [r for r in rows if a <= int(r.split()[0])-start < b]
        assert segment(pad, 0, 125) == [f"{start} A 5"]
        assert segment(pad, 1262, 1500) == segment(original, 1262, 1500)
        assert len(segment(pad, 125, 1262)) == 12
        assert segment(pad, 125, 1262) != segment(original, 125, 1262)
    print("PASS third line through nine parks, original menus, disjoint valid inputs")
