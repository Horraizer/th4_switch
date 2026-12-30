"""Fetch the three open-source inputs once. Leave game files to the user."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PINS = {
    "android": ("UnknuwProjects/THPS4-Port-Android", "b0a0e4286fbb016f7eff8d8e394d1df532b145c8",
                ["config/game.toml", "src/game/hooks.cpp", "src/game/bridge.cpp", "LICENSE"]),
    "sdk": ("UnknuwProjects/XboxXBERecomp", "1ee7d18290fae42e9c1e10c4fc73c3e6c6e8cb12",
            ["runtime/", "tools/recomp/", "xdk/", "LICENSE", "LICENSE-MIT", "THIRD_PARTY.txt"]),
    "fnr": ("xsaja/fnr3-nx", "b6e78c2cfe7d75870e8e2458c9a6920f59e00dea",
            ["switch/", "sdk/runtime/", "sdk/harness/", "LICENSE", "SDK-LICENSE.txt",
             "LICENSES.txt", "THIRD_PARTY.txt"] +
            ["third_party/" + part + "/" for part in
             ("glslang", "imgui", "smaa", "SPIRV-Cross", "tomlplusplus", "uam", "zydis")]),
}


def git(path, *args):
    return subprocess.check_output(["git", "-C", str(path), *args])


def verify():
    for name, (_, commit, paths) in PINS.items():
        path = ROOT / "refs" / name
        if not (path / ".git").is_dir():
            raise SystemExit("Missing " + name + ". Run tools/deps.py first.")
        if git(path, "rev-parse", "HEAD").decode().strip() != commit:
            raise SystemExit("Unexpected revision in refs/" + name)
        if git(path, "status", "--porcelain", "--untracked-files=all"):
            raise SystemExit("Local edits in refs/" + name + ". Preserve them outside this build first.")
        for rel in paths:
            if not (path / rel).exists():
                raise SystemExit("Missing input: refs/" + name + "/" + rel)


def main():
    ROOT.as_posix().encode("ascii")
    for name, (repo, commit, paths) in PINS.items():
        path = ROOT / "refs" / name
        if path.exists():
            print("Keeping existing", name)
            continue
        print("Fetching", repo, commit, flush=True)
        path.mkdir(parents=True)
        git(path, "init", "--quiet")
        git(path, "config", "core.autocrlf", "false")
        git(path, "remote", "add", "origin", "https://github.com/" + repo + ".git")
        git(path, "sparse-checkout", "set", "--no-cone", *["/" + p for p in paths])
        git(path, "fetch", "--no-tags", "--depth=1", "--filter=blob:none", "origin", commit)
        git(path, "switch", "--detach", commit)
    verify()
    print("All dependency revisions verified.")


if __name__ == "__main__":
    main()
