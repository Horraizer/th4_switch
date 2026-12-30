[THPS4 Switch](../README.md) / Build guide

# Build for Nintendo Switch

Start in PowerShell on Windows x64. The first two steps work without the
game. To build the Switch program, you will also need your own extracted
copy of the original Xbox release.

[Prepare the source](#prepare-the-source) &middot;
[Check the game](#check-the-game) &middot;
[Build](#build-and-verify) &middot;
[Launch](#launch-on-switch)

## Set up the toolchain

Use a short ASCII path. The build scripts expect the following layout.

| Purpose | Tested tools |
| --- | --- |
| Source preparation | Git with sparse checkout, Python 3.12 |
| PC tools and tests | CMake 3.29, Ninja, MinGW GCC 13 |
| Switch build | devkitA64 r30, libnx 4.12, deko3d 0.5, switch-cmake, switch-tools, CMake and Ninja in MSYS2 |

The scripts look for MinGW in `C:/Strawberry/c/bin` and start Bash from
`C:/msys64/usr/bin/bash.exe`. Install devkitPro under
`C:/msys64/opt/devkitpro` for the Switch build.

```powershell
git clone https://github.com/Horraizer/th4_switch.git
Set-Location th4_switch
$env:PATH = "C:/Strawberry/c/bin;" + $env:PATH
```

If you already have the source, open PowerShell at the repository root
and run just the PATH command. Run all remaining commands from this root.

## Prepare the source

```powershell
py -3.12 -B tools/deps.py
py -3.12 -B tools/prepare.py --source-only
py -3.12 -B tests/platform.py
```

After cloning, only the first command needs the network. It checks out
[three pinned projects](../NOTICE.md) under `refs/`. Keep those directories
clean. The second command writes the adapted C++ under `work/` without
translating an Xbox executable. The last command tests platform behavior
with simulated services.

You can stop here to [explore the code](DEVELOPMENT.md) without the game
or a console.

## Check the game

Copy the complete extracted Xbox disc into the folder below. Keep the
original filenames and directory structure.

```text
work/input/Tony Hawk's Pro Skater 4/
  default.xbe
  data/
  ...remaining original disc files
```

The supported Xbox title ID is `41560017`. The build expects a
1,904,640-byte executable. Other executables are rejected.

```powershell
$xbe = "work/input/Tony Hawk's Pro Skater 4/default.xbe"
(Get-FileHash -LiteralPath $xbe -Algorithm SHA256).Hash
```

The expected SHA-256 is `9f8a8a3846591b858610420bb19337ef55c9bf80def4a92891301a294c35cf2b`.
Letter case does not matter.

## Build and verify

```powershell
py -3.12 -B tools/build.py --recompile --jobs 6
py -3.12 -B tools/stage.py
py -3.12 -B tools/build.py --verify
```

1. **Build.** Compile the recompiler, translate your local Xbox executable
   and link the Switch program. Omit `--recompile` for later builds with
   the same input.
2. **Stage.** Check the title and disc inventory, then copy the program,
   settings and game into `out/sd/`.
3. **Verify.** Compare the staged files against the local build and game.

> Keep `work/`, `build/`, `out/`, `logs/` and the SD contents private.
> They can contain game files and translated code. The identity test
> writes copies of `default.xbe` under `logs/`.

Staging refuses to overwrite a folder. For a second build, pick a fresh
name and use it for both commands. The shortcut `tools/build.py --verify`
always checks the default `out/sd/` folder.

```powershell
py -3.12 -B tools/stage.py --name sd02
py -3.12 -B tools/stage.py --check --name sd02
```

## Launch on Switch

Back up your saves before testing. Copy the staged `switch` directory
to the root of the SD card. Preserve any existing `hdd` folder.

```text
sdmc:/switch/thps4-nx/
  THPS4.nro
  thps4-settings.toml
  game/
    default.xbe
    data/
```

Hold <kbd>R</kbd> while opening an installed title to launch hbmenu with
full memory, then select **THPS4**. Album applet mode is rejected.
The game displays Xbox prompts. Use the [button map](../README.md#controls)
to find the corresponding Switch buttons.

## Diagnostics

Press <kbd>L3</kbd> + <kbd>R3</kbd> on controller 1 to toggle the FPS
counter for this session. It appears at the top after the first sample.
For a persistent setting, edit the staged
[thps4-settings.toml](../thps4-settings.toml) beside the NRO.

| Setting | Effect |
| --- | --- |
| `show_fps = false` | Start with the counter hidden. The shortcut still works. |
| `gpu_draw_times = true` | Enable detailed timing for diagnostics. Add this line if absent. |

First-use shader compilation can cause stalls. Check
`sdmc:/switch/thps4-nx/logs/` after launch. See the
[developer checks](DEVELOPMENT.md#check-shaders) to prepare an optional
shader cache locally.
