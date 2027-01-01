from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from compare_cores import compare, observe

template = """[    0.021]   core_layout = true
[    0.021]   fps_cap = 60
[    0.021]   gpu_draw_times = false
[    0.022] cpu19: build """ + "b" * 40 + """
[    0.022] cpu19: core_layout=1 profile=0
[    2.020] threads: title core 1 mask 2
[    2.020] threads: render core 2 mask 4
[    2.020] threads: service core 0 mask 1
[  103.755] perf: 57.6 fps, screen 1280x720, guest 640x480, render scale 2.000 x 1.500 (deko3d), wide_view off, draw_copy on
[  103.755] perf: pacing: 104 of 576 frames over 18 ms, 9 over 25 ms, 4 over 34 ms, longest 59.6 ms
[  103.755] perf: ms a frame: rec 6.09, wait 0.75 (0.00/0.00/0.00/0.21/0.00/0.55), rt 15.25, gpu 5.61, idle 0.00; 1858 draws, 0 waits a frame
[  103.755] perf: sampled CPU phases, constants reused 82%, 0 shaders compiled, pipeline reuses 780547
"""
other = template.replace("=1 profile", "=0 profile").replace("true","false")
other = other.replace(" core ", " inherited core ").replace("2 mask 4", "0 mask 7")
a = observe(template, True, 100, 110)
compare(a, observe(other, False, 100, 110))
for key, change in (("mask 7","mask 0"), ("=0 profile", "=1 profile"), ("profile=0","profile=1"),
                    ("1858 draws","310 draws"), ("1280","1920"), ("0 shaders","1 shaders"),
                    ("104 of","700 of"), ("0 shaders",""), ("b"*40,"c"*40),
                    ("rec 6.09","rec -6.09"), ("fps_cap = 60", "fps_cap = 30"),
                    ("gpu_draw_times = false","gpu_draw_times = true"),
                    ("perf: pacing", "app: out of focus\n[  103.755] perf: pacing")):
    try:
        assert key in other
        compare(a, observe(other.replace(key, change), False, 100, 110))
    except ValueError:
        continue
    raise AssertionError("invalid A/B accepted: " + key)
paused = other.replace("[  103.755] perf:", "[   99.600] app: out of focus\n[   99.800] app: back in the game\n[  103.755] perf:", 1)
try:
    observe(paused, False, 100, 110)
except ValueError as err:
    assert "focus" in str(err)
else:
    raise AssertionError("HOME before first selected timestamp accepted")
print("PASS matching windows and 14 negative controls")
