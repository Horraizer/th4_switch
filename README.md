# ![Tony Hawk's Pro Skater 4 for Nintendo Switch](art/switch.svg)

<p align="center">
  <a href="https://github.com/Horraizer/th4_switch/releases/tag/v0.24"><strong>Release 0.24</strong></a> &middot;
  <a href="docs/BUILD.md"><strong>Build guide</strong></a> &middot;
  <a href="#controls"><strong>Controls</strong></a> &middot;
  <a href="docs/DEVELOPMENT.md"><strong>Tests</strong></a>
</p>

This experimental Nintendo Switch port translates the original Xbox
version of **Tony Hawk's Pro Skater 4** into C++ and renders it with
**deko3d**.

> **Source only.** Build locally with your own extracted Xbox copy.
> The release contains no NRO or game files.

## Start here

- **[Build for Switch](docs/BUILD.md)** on Windows and prepare your SD card.
- **[Run the platform tests](docs/BUILD.md#prepare-the-source)** without the game or a console.
- **[Follow a draw](docs/DEVELOPMENT.md#follow-a-draw)** from the Xbox command queue to deko3d.

## Status

The target is **60 FPS at stock clocks** with VSync. The port uses
the Xbox widescreen camera and fits the HUD to its original proportions.
Choose `16:9` (default) or `4:3` in [settings](thps4-settings.toml).

For an existing SD install, use the [small update](docs/BUILD.md#updating).
The renderer reuses unchanged draw state and geometry and keeps the
original view distance. Version 0.24 targets busy views in Kona,
Shipyard and the other Free Skate parks. It validates common groups
of palette and target headers together, uses the vertex range already
found while copying indices and groups resource tracking checks.
Every live header and captured geometry byte is still checked.
The [CPU report](docs/CPU.md) compares samples before and after ZR.

With 0.23 installed, replace only `THPS4.nro`. Keep your shader cache and
settings. If you enabled sampling, set `profile = false` for normal play.
Press L3 + R3 twice from startup, releasing both sticks between presses,
to see the frame graph.

Earlier versions optimized the camera visibility and
matrix calculations used in busy scenes. The game thread finds the
vertex range while copying index data and spends less time comparing
resource headers. The renderer reuses more samplers across draws.
Game, rendering and service threads keep their separate cores.
The [test guide](docs/DEVELOPMENT.md) explains which checks run
on a PC and what still needs a Switch.

| Area | Coverage |
| --- | --- |
| Build | Windows builds the Switch program and verifies the SD folder. |
| College | The PC replay checks input, draw order and projected shadows. |
| Levels | The PC tour checks all nine Free Skate levels. Full progression still needs playtesting. |
| Switch | The 0.24 changes need a stock-clock test on hardware. |
| Network | Online play and System Link are outside this release. |

## Controls

Press both sticks together (<kbd>L3</kbd> + <kbd>R3</kbd>) on controller 1
to toggle FPS on the first press. Release both sticks and press them
together a second time for FPS, the latest frame interval in milliseconds,
the worst of the last 60 intervals and a graph. A third press restores
the startup view. The shortcut does not change your settings.

Follow the on-screen Switch buttons on paired Joy-Cons or a Pro Controller.
The bottom button is <kbd>B</kbd> for ollies and menu confirmation.
The right button is <kbd>A</kbd> for going back, grabs and talking to characters.
Version 0.7.1 spells out <kbd>A</kbd> for Back and <kbd>B</kbd> for Accept
in Career Options. The old Xbox names below are for
reference when using a guide.

![Xbox A, B, X and Y correspond to Switch B, A, Y and X](art/buttons.svg)

| Original Xbox control | Switch button |
| --- | --- |
| Start / Back | <kbd>+</kbd> / <kbd>-</kbd> |
| White / Black | <kbd>L</kbd> / <kbd>R</kbd> |
| Left / right trigger | <kbd>ZL</kbd> / <kbd>ZR</kbd> (digital) |

[Settings](thps4-settings.toml) &middot;
[Logs](docs/BUILD.md#diagnostics) &middot;
[Developer checks](docs/DEVELOPMENT.md#run-the-checks)

## Credits

Built on [THPS4-Port-Android](https://github.com/UnknuwProjects/THPS4-Port-Android)
and [XboxXBERecomp](https://github.com/UnknuwProjects/XboxXBERecomp) by
UnknuwProjects, with the [fnr3-nx](https://github.com/xsaja/fnr3-nx)
Switch runtime and renderer by xsaja.

The port adaptations use [GPL v3](LICENSE). The original SDK components
retain their [MIT notice](LICENSE-MIT). See [source provenance](NOTICE.md)
for exact revisions and changes.

This is an unofficial project. The game and its trademarks belong to their
respective owners. No license to the game is included.
