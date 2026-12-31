"""A second line through each Free Skate park, with longer play between loads."""
from pathlib import Path


def script():
    short = Path(__file__).with_name("tour11.txt").read_text("ascii")
    lines = [row for row in short.splitlines() if int(row.split()[0]) < 1950]
    for park in range(9):
        start = 1950 + 1500 * park
        def press(offset, buttons, length=5):
            lines.append(f"{start+offset} {buttons} {length}")
        right, left = ("LSR", "LSL") if park in (0, 1, 4, 6, 8) else ("LSL", "LSR")
        press(0, "A")
        press(125, "LS+A", 155)
        press(290, "LS+X", 16)
        press(330, "LS+A", 171)
        press(525, right, 23)
        press(555, "LS+A", 165)
        press(750, "LS+Y", 36)
        press(805, left, 24)
        press(840, "LS+A", 176)
        press(1060, right, 31)
        press(1110, "LS+A", 116)
        if park < 8:
            press(1262, "START")
            press(1298, "DOWN", 4)
            press(1320, "A")
            for j in range(park + 1):
                press(1375 + 14*j, "DOWN", 4)
    return ("\n".join(lines) + "\n").encode("ascii")


if __name__ == "__main__":
    import tour11 as tour
    pad = script().decode("ascii").splitlines()
    assert [int(row.split()[0]) for row in pad] == sorted(int(row.split()[0]) for row in pad)
    assert len([row for row in pad if row.endswith(" START 5")]) == 8
    lines = [r"open d:\data\pre\skateshopscn.prx"]
    for level, frame in zip(tour.LEVELS, tour.EXTENDED):
        assert f"{frame-450} A 5" in pad and f"{frame+660} LS+A 116" in pad
        lines.append(rf"open d:\data\pre\{level}scn.prx")
        for suffix in tour.SUFFIXES:
            lines.append(rf"read d:\data\pre\{level}{suffix}.prx at 0: 12 of 12")
        for i in range(frame - 300, frame + 721, 60):
            lines.append(f"renderer: frame {i}, {i*500} draws, 0 empty frames")
    log = "\n".join(lines)
    assert tour.check(log, lambda p: 12, extended=True) == dict.fromkeys(tour.LEVELS, 510000)
    for frame in tour.EXTENDED:
        for missing in range(frame - 300, frame + 721, 60):
            try:
                tour.check(log.replace(f"frame {missing},", "missing,"), lambda p: 12, extended=True)
            except ValueError:
                continue
            raise AssertionError("Accepted missing extended frame")
    print("PASS extended inputs, nine level intervals and missing frame controls")
