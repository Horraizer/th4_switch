"""Direct London stress ride using the supported Xbox release."""
from pathlib import Path
import os
import re
import subprocess
import sys
import batches17


def script():
    source = (Path(__file__).resolve().parent/"san_francisco.txt").read_text("ascii").splitlines()
    out = [s for s in source if int(s.split()[0]) < 1790]
    out.extend(f"{1790+25*i} DOWN 5" for i in range(5))
    out.extend(s for s in source if 1950 <= int(s.split()[0]) < 3300)
    for i in range(4):
        start = 3360+i*390
        out.extend([f"{start} LS+A 135", f"{start+146} RT 5",
                    f"{start+166} {'LSR' if i%2==0 else 'LSL'}+A 27",
                    f"{start+207} LS+A 162"])
    return ("\n".join(out)+"\n").encode("ascii")


def run(tag):
    os.chdir(Path(__file__).resolve().parents[1])
    if not re.fullmatch("[a-zA-Z0-9_-]+",tag):
        raise ValueError(tag)
    d = Path("logs",tag).resolve()
    d.mkdir()
    (d/"pad.txt").write_bytes(script())
    env = dict(os.environ,CAP="0",REF="0",SCRIPT=str(d/"pad.txt"),THPS_FRAME_TARGET="4900",
               THPS_VERIFY_QUADS="1",THPS_VERIFY_STATIC="1",THPS_VERIFY_STATE="1",
               THPS_VERIFY_SHADOWS="1",THPS_VERIFY_REVERT="1",THPS_ALL_DRAWS="1")
    with (d/"console.txt").open("xb") as f:
        subprocess.run([Path("build/smoke/smoke.exe").resolve(),
                        Path("work/input/Tony Hawk's Pro Skater 4").resolve(),"210"],
                       cwd=d,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=240,check=True)
    text=(d/"console.txt").read_text("utf-8","replace")
    check(text)
    # Keep every draw count and read intact, delay only the last archive.
    marker = text.index("renderer: frame 2160,")
    tail = text[text.index("renderer: frame 3000,"):]
    for suffix in ("scn","","ped","col"):
        name = "lon"+suffix+".prx"
        pattern = r"(?im)^.*read d:\\data\\pre\\"+re.escape(name)+r" at .*$"
        reads = re.findall(pattern,text[:marker])
        if not reads:
            raise AssertionError("No reads to delay for "+name)
        late = re.sub(pattern,"",text[:marker])+text[marker:-len(tail)]
        try:
            check(late+"\n".join(reads)+"\n"+tail)
        except ValueError as error:
            if str(error)!="Missing London frames":
                raise
        else:
            raise AssertionError("Accepted late load of "+name)
    print("PASS all four delayed London archive controls")


def check(text):
    result = re.search(r"test result: (\d+) presents", text)
    if not result or int(result[1]) < 4900 or "[error]" in text or "[fatal]" in text:
        raise ValueError("Incomplete stress ride")
    scenes = re.findall(r"open d:\\data\\pre\\(\w+)scn\.prx", text.lower())
    if scenes != ["skateshop","lon"]:
        raise ValueError("Wrong scene")
    last = 0
    for suffix in ("scn","","ped","col"):
        filename = "lon"+suffix+".prx"
        size = (Path("work/input/Tony Hawk's Pro Skater 4/data/pre")/filename).stat().st_size
        total = 0
        pattern = r"read d:\\data\\pre\\"+re.escape(filename)+r" at ([0-9a-f]+): (\d+) of"
        for match in re.finditer(pattern,text,re.I):
            last = max(last,match.end())
            pos, n = match.groups()
            if int(pos,16)!=total or int(n)==0:
                raise ValueError("Non-contiguous input "+filename)
            total += int(n)
        if total!=size:
            raise ValueError("Incomplete input "+filename)
    if "kernel imports resolved, 0 missing" not in text or "threaded shadow pair map=256x256" not in text:
        raise ValueError("Missing runtime checks")
    rows = [(int(a),int(b),int(c)) for a,b,c in re.findall(
        r"renderer: frame (\d+), (\d+) draws, (\d+) empty frames",text[last:]) if 2160<=int(a)<=4800]
    if [r[0] for r in rows]!=list(range(2160,4801,60)) or any(r[2] for r in rows):
        raise ValueError("Missing London frames")
    spans = [b[1]-a[1] for a,b in zip(rows,rows[1:])]
    if min(spans)<=0 or max(spans)<60000:
        raise ValueError("Route missed the busy scene")
    periods, _, _, _ = batches17.check(text, int(result[1]))
    for pattern in (r"verified headers: states (\d+), total (\d+), skipped (\d+)",
                    r"verified register bytes: skipped (\d+) checked (\d+)"):
        counts = re.findall(pattern,text)
        if len(counts)<periods//600 or any(min(map(int,row))<=0 for row in counts):
            raise ValueError("Incomplete replay coverage")
    if not re.search(r"static vertices [1-9]\d* KiB reused, indices [1-9]\d* KiB reused",text):
        raise ValueError("Missing geometry reuse")
    print("PASS London, 2640 scripted frames after loading, min/max draws per 60",min(spans),max(spans))
    print("PASS replay and route-wide shadow setup,",result[0],"mixer underrun reports",text.count("ran dry"))


if __name__ == "__main__":
    run(sys.argv[1])
