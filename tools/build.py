"""Local build and verification entry point. It does not access the network or a device."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
root.as_posix().encode("ascii")
os.chdir(root)
os.environ["PATH"] = "C:/Strawberry/c/bin;" + os.environ["PATH"]
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
os.environ["PYTHONUTF8"] = "1"

def scan():
    allowed = set(range(32, 127)) | {9, 10, 13}
    files = [Path("CMakeLists.txt"), Path("thps4-settings.toml")]
    if Path("README.md").is_file():
        files.append(Path("README.md"))
    paths = 0
    for path in Path(".").rglob("*"):
        paths += 1
        name = path.as_posix()
        if not set(name.encode("ascii")) <= allowed:
            raise SystemExit("Invalid path")
        if path.is_file() and (name.startswith("tests/") or name.startswith("tools/") or
                               (name.startswith("work/") and not name.startswith("work/input/"))):
            files.append(path)
    for path in files:
        if re.search(rb"[^\x09\x0A\x0D\x20-\x7e]", path.read_bytes()):
            raise SystemExit("Unexpected byte: " + str(path))
    print("ASCII OK", paths, "paths,", len(files), "project and generated source files", flush=True)

def run(*cmd):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run(cmd, check=True)

def script(name, *args):
    run(sys.executable, "-B", name, *args)

def msys(cmd):
    # The program and sources live in the private ASCII root.
    path = root.as_posix()
    drive, sub = path.split(":", 1)
    if not re.fullmatch("[A-Za-z]", drive) or not re.fullmatch(r"[/a-zA-Z0-9._ -]+", sub):
        raise SystemExit("Use an ASCII drive path")
    prefix = ("set -e; cd /" + drive.lower() + "'" + sub + "'; export DEVKITPRO=/opt/devkitpro; "
              "export PATH=/opt/devkitpro/tools/bin:/opt/devkitpro/devkitA64/bin:/usr/bin:$PATH; ")
    run("C:/msys64/usr/bin/bash.exe", "-lc", prefix + cmd)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--recompile", action="store_true", help="Regenerate the guest from the exact supported local XBE")
    p.add_argument("--test-build", action="store_true")
    p.add_argument("--verify", action="store_true", help="Verify the existing private SD copy")
    p.add_argument("--jobs", type=int, default=6, choices=range(1, 17))
    args = p.parse_args()
    Path("logs").mkdir(exist_ok=True)
    scan()
    if args.verify:
        script("tools/stage.py", "--check")
        return
    from deps import verify
    verify()
    run("cmake", "-S", "tools", "-B", "build/host", "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release")
    run("cmake", "--build", "build/host", "-j", str(args.jobs))
    script("tools/prepare.py", *(["--recompile"] if args.recompile else []))
    msys("cmake -S . -B build/nx -G Ninja -DCMAKE_TOOLCHAIN_FILE=$DEVKITPRO/cmake/Switch.cmake "
         "-DCMAKE_BUILD_TYPE=Release && ninja -C build/nx -j" + str(args.jobs) + " thps4_nro thps4_forwarder_nro && "
         "aarch64-none-elf-nm -C --defined-only build/nx/thps4.elf > logs/nm.txt")
    if args.test_build:
        script("tests/aliases.py")
        for src, dst, target in [("tests", "build/smoke", "smoke"), ("tests/shaders", "build/shaders", "check_dk")]:
            run("cmake", "-S", src, "-B", dst, "-G", "Ninja")
            run("cmake", "--build", dst, "--target", target, "-j", str(args.jobs))
    scan()

if __name__ == "__main__":
    main()
