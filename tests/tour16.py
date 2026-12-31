"""Exercise the projection destructor on moving lines in all nine parks."""
import re
import late13
from tour11 import LEVELS


def script():
    rows = late13.script().decode("ascii").splitlines()
    result = [l for l in rows if int(l.split()[0]) < 1950]
    for i in range(len(LEVELS)):
        base = 1950 + 1500 * i
        result.append(f"{base} A 5")
        for offset in (150, 270, 390, 510, 630):
            result.append(f"{base+offset} RT 4")
        result.extend(l for l in rows if 670 <= int(l.split()[0])-base < 1500)
    end = 0
    for row in result:
        first, _, length = row.split()
        assert int(first) >= end and int(length)>0
        end = int(first)+int(length)
    return ("\n".join(result)+"\n").encode("ascii")


def check(text):
    idle = [int(f) for f in re.findall(r"verified idle frame (\d+):", text)]
    scratch = [tuple(map(int,row)) for row in re.findall(
        r"verified projection frame (\d+): (\d+) saved (\d+) retained", text)]
    if not idle:
        raise ValueError("Missing synchronization diagnostics")
    for i, park in enumerate(LEVELS):
        start = 2100 + 1500*i
        samples = [(f,n,k) for f,n,k in scratch if start <= f < start+560]
        if not samples or not any(n for _,n,_ in samples):
            raise ValueError("No trigger generated projected scratch in " + park)
        if any(k or f in idle for f,_,k in samples):
            raise ValueError("Projection still caused a wait in " + park)
        print(park, len(samples), "projection frames,", sum(n for _,n,_ in samples), "scratch skips")
