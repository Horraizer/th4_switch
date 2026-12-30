# Tony Hawk's Pro Skater 4 for Nintendo Switch

**0.1 | Experimental homebrew | Source only**

This port uses static recompilation of the original Xbox executable and a
deko3d renderer for Switch. You supply your own extracted Xbox game. The
repository and release contain no NRO, Xbox executable, translated game
code, assets, shader cache or game audio.

The default profile targets 60 FPS with VSync and the original 4:3 aspect
ratio. The PC harness reaches College and checks projected shadows, ordered
quad submission and controller input. Switch frame rate, on-device graphics,
audio, save compatibility and full game progression remain unverified.
Online play and System Link are outside this release.

## Source map

The port is maintained as C++ additions and transformations over three
pinned open-source projects. This keeps the platform changes separate from
the game program. The resulting C++ is available locally even without a
game executable.

| Source | Responsibility |
| --- | --- |
| [tools/deps.py](tools/deps.py) | Fetch and check upstream source revisions |
| [tools/prepare.py](tools/prepare.py) | Assemble the Switch host, XDK 4928 runtime, hooks and PC harness |
| [tools/particles.py](tools/particles.py), [packet.inc](tools/packet.inc), [queue.inc](tools/queue.inc) | Decode and batch compatible immediate quads in order |
| [tools/optimize.py](tools/optimize.py), [render_cache.h](tools/render_cache.h) | Render queue, texture updates, deko3d state reuse, file and audio handling |
| [tools/shadows.py](tools/shadows.py), [depth_bias.h](tools/depth_bias.h) | Projected shadows and shared polygon offsets |
| [tests](tests) | Silent host, regression tests and shader checks |

## Prepare the source

Use a short ASCII path. The tested build environment is Windows x64 with
Git, Python 3.12, CMake 3.29, Ninja and MinGW GCC 13. The scripts add
`C:/Strawberry/c/bin` to PATH. The Switch build uses devkitPro under
`C:/msys64/opt/devkitpro` with devkitA64 r30, libnx 4.12, deko3d 0.5,
switch-cmake, switch-tools, CMake and Ninja in MSYS2.

Run the following commands in PowerShell from the repository root.

```powershell
$env:PATH = "C:/Strawberry/c/bin;" + $env:PATH
py -3.12 -B tools/deps.py
py -3.12 -B tools/prepare.py --source-only
py -3.12 -B tests/platform.py
```

Only the dependency step needs the network. It creates sparse checkouts
under `refs/`. Keep them clean. The source-only step writes the adapted C++
to `work/runtime`, `work/switch`, `work/src` and `work/test`. It does not
generate game code. The platform test uses simulated services and requires
neither the game nor a console.

## Build locally with your own game

The supported original Xbox title ID is `41560017`. The expected
`default.xbe` is 1,904,640 bytes with SHA-256
`9f8a8a3846591b858610420bb19337ef55c9bf80def4a92891301a294c35cf2b`.
Other executables are rejected. Place the complete extracted disc tree here.
Preserve the original files and folder structure.

```text
work/input/Tony Hawk's Pro Skater 4/
  default.xbe
  data/
  ...remaining original disc files
```

```powershell
py -3.12 -B tools/build.py --recompile --jobs 6
py -3.12 -B tools/stage.py
py -3.12 -B tools/build.py --verify
```

The first command builds the host recompiler and translates your executable
locally before linking the Switch program. For incremental builds with the
same input, omit `--recompile`. Staging verifies the executable and disc
inventory and creates `out/sd`. It refuses to overwrite an existing folder.
For another run, pass a new name to both `tools/stage.py --name NAME` and
`tools/stage.py --check --name NAME`. Keep the generated program and SD
folder private. They contain game-derived code and game files.

Copy the staged `switch` directory to the root of the SD card. Preserve any
existing `hdd` folder. The executable should be at
`sdmc:/switch/thps4-nx/THPS4.nro`. Launch hbmenu in full-memory mode by
holding R while opening an installed title. Album applet mode is rejected.

## Controls and diagnostics

For paired Joy-Cons or a Pro Controller the physical button positions follow
the Xbox layout. Prompts use Xbox labels.

| Switch | Xbox |
| --- | --- |
| B, A, Y, X | A, B, X, Y |
| Plus, Minus | Start, Back |
| L, R | White, Black |
| ZL, ZR | Left and right triggers, digital on Switch |

See [thps4-settings.toml](thps4-settings.toml) for defaults. Set
`show_fps = false` to hide the counter. Add `gpu_draw_times = true` for
detailed timing. Check `switch/thps4-nx/logs/` after launch. First-use shader
compilation can cause stalls. Back up saves before testing.

## Optional developer checks

Use fresh log and stage names. The PC harness never opens an audio output
device. It cannot establish Switch frame times or sound quality.

```powershell
py -3.12 -B tools/build.py --test-build --jobs 6
py -3.12 -B tests/identity.py identity01
g++ -std=c++20 -O2 -Iwork/runtime -Iwork/generated tests/mirror.cpp -o build/smoke/mirror.exe
build/smoke/mirror.exe
g++ -std=c++20 -O2 -Iwork/runtime tests/depth_bias.cpp -o build/smoke/depth_bias.exe
build/smoke/depth_bias.exe
$env:THPS_VERIFY_QUADS = "1"
$env:THPS_VERIFY_STATE = "1"
build/smoke/smoke.exe --particles
Remove-Item Env:THPS_VERIFY_QUADS
Remove-Item Env:THPS_VERIFY_STATE
py -3.12 -B tests/run.py college01 --verify-state --verify-quads --verify-shadows
py -3.12 -B tests/run.py reference01 --reference --verify-shadows
py -3.12 -B tests/collect.py cache01 college01
py -3.12 -B tools/stage.py --name cached01 --cache logs/cache01/shadercache
py -3.12 -B tools/stage.py --check --name cached01 --cache logs/cache01/shadercache
```

## Credits and license

This unofficial project is independent of the original game developers,
publishers and console manufacturers. The game and its trademarks belong
to their respective owners.

The port adaptations are distributed under [GNU GPL version 3](LICENSE).
The original SDK components retain their [MIT notice](LICENSE-MIT).
See [NOTICE.md](NOTICE.md) for upstream revisions, credits and changes.
No license to the game is included.
