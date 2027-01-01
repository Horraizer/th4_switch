"""Guard raw projection values in the host equivalent of the unit 92 exception."""
from pathlib import Path
import os
import re
import runpy
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
os.chdir(root)
# Run the unmodified baseline before extracting the same comparison source.
cpp = runpy.run_path("tests/emit15.py")["cpp"]
cmake = Path("tools/pgo19.cmake").read_text("ascii")
mode = cmake.index('set(THPS_PGO_SESSION')
override = re.search(r'set_property\(SOURCE "\$\{PACKED\}/x86_recomp\.92\.cpp" APPEND PROPERTY COMPILE_OPTIONS\s+([^)]+)\)',
                     cmake[mode:])
assert override and cmake[mode:].index("-fbranch-probabilities") < override.start()
exclude = override[1].split()
assert exclude == ["-fno-branch-probabilities", "-fno-profile-partial-training", "-fno-profile-correction"]
flags = ["g++", "-std=c++20", "-O2", "-fno-strict-aliasing", "-fsigned-char",
         "-fno-fast-math", "-ffp-contract=off", "-fomit-frame-pointer", "-fno-math-errno",
         "-fno-profile-values", "-Iwork/runtime", "-Iwork/generated"]

with tempfile.TemporaryDirectory(prefix="th4-arcs19-") as temp:
    d = Path(temp)
    src = d / "raw.cpp"
    src.write_bytes(cpp.encode("ascii"))
    exe = d / "check.exe"
    for mode_flags in (["-fprofile-arcs", "-fprofile-update=atomic"],
                       ["-fbranch-probabilities", "-fprofile-partial-training", "-fprofile-correction",
                        "-Werror=coverage-mismatch", "-Werror=missing-profile", *exclude]):
        subprocess.run([*flags, *mode_flags, src, "-o", exe], check=True)
        out = subprocess.check_output([exe], timeout=60)
        assert b"PASS 16384 CPU" in out and any(d.glob("*.gcda"))
print("PASS raw projection, host arc collection and untrained unit 92")
