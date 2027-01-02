[THPS4 Switch](../README.md) / Development

# Inside the port

The repository keeps the Switch adaptations separate from the Xbox program.
Start with [source preparation](BUILD.md#prepare-the-source) to inspect the
resulting C++ without game data. Make persistent changes in `tools/`.
Running preparation again regenerates the files in `work/`.

## Source map

| Start here | What to follow |
| --- | --- |
| [deps.py](../tools/deps.py) | The exact Xbox recompiler, Android port and Switch renderer revisions. |
| [prepare.py](../tools/prepare.py) | Source selection, XDK 4928 hooks, memory aliases, Switch startup and the PC harness. |
| [resources.py](../tools/resources.py) | Guest allocation errors, thread startup, sound buffers and target retirement. |
| [particles.py](../tools/particles.py) | How the command reader recognizes complete quad lists and resumes after other packets. |
| [optimize.py](../tools/optimize.py) | State submission, deko3d bindings, file caching, controller polling and audio fallback. |
| [faststate.py](../tools/faststate.py) | Register write coverage and the full-state verification path. |
| [geometry.py](../tools/geometry.py) | Index ranges on immutable snapshots and byte-checked reuse within one batch. |
| [cores.cpp](../tools/cores.cpp) | Current-thread placement, process mask and confirmation in the startup log. |
| [layout03.py](../tools/layout03.py) | Per-thread fixed function layout and per-draw input formats. |
| [producer03.py](../tools/producer03.py) | Which state changes mark additional register blocks for comparison. |
| [gpu03.py](../tools/gpu03.py) | Pipeline state reuse across texture, viewport and constant updates. |
| [geometry04.py](../tools/geometry04.py) | Single-stream FVF capture and the 24-byte triangle strip layout. |
| [point04.inc](../tools/point04.inc) | Native point transforms, original calculation order and exceptional cases. |
| [texture05.py](../tools/texture05.py) | Texture sizes, palette handling and direct packed DXT uploads. |
| [submit05.py](../tools/submit05.py) | Per-batch resource lifetime tracking. |
| [occlusion05.inc](../tools/occlusion05.inc) | Sphere tests against five planes with the original early exits and hit counters. |
| [device_ref06.inc](../tools/device_ref06.inc) | Common buffer references and fallback to the original code for parent surfaces and final release. |
| [queue06.py](../tools/queue06.py) | Dirty register blocks and batch recycling under the queue lock. |
| [vertex06.py](../tools/vertex06.py) | Packed vertex snapshots and clearing active streams after replay. |
| [texture06.py](../tools/texture06.py) | Bounded texture comparisons and full hash fallback. |
| [timing06.py](../tools/timing06.py) | Sampling game and render thread costs with [cpu06.h](../tools/cpu06.h). |
| [sphere07.inc](../tools/sphere07.inc) | Camera plane tests after the original point transform, including the equality cases. |
| [matrix07.inc](../tools/matrix07.inc) | Matrix row products with the same pairwise addition order and x87 state. |
| [geometry07.py](../tools/geometry07.py) | Simultaneous index capture and unsigned range calculation. |
| [queue07.py](../tools/queue07.py) | Short and full resource records and fixed-size state comparisons. |
| [stack10.py](../tools/stack10.py) | Direct calls and register restores that can share a single guest stack address translation. |
| [traverse11.py](../tools/traverse11.py) | Fast address translation for scene nodes and guest stack reads on the visibility path. |
| [draw11.py](../tools/draw11.py) | Empty command walks, combiner restores and mapped pixel constants. |
| [queue11.py](../tools/queue11.py) | Find changed register blocks during the first comparison. |
| [gpu11.py](../tools/gpu11.py) | Render-thread draw constants, light resets and exact color reuse. |
| [gpu10.py](../tools/gpu10.py) | Transform reuse and pixel shader selection across unrelated state updates. |
| [gpu07.py](../tools/gpu07.py) | Direct texture format lookup and sampler reuse by mip count and clamp mode. |
| [gpu04.py](../tools/gpu04.py) | Fixed-function vertex selection and sampler reuse. |
| [dynamic.py](../tools/dynamic.py) | Command invalidation and the separate [HUD viewport](../tools/hud.h). |
| [presentation.inc](../tools/presentation.inc) | [Switch glyphs](../tools/switch_prompts.h), literal button names and host camera checks. |
| [shadows.py](../tools/shadows.py) | How the renderer and test harness track the shadow map and receiving surface. |

### Follow a draw

1. **Decode the packet.** Start in `work/runtime/xdk/d3d8.cpp`.
   [packet.inc](../tools/packet.inc) handles the supported immediate quad
   layout. [EndPush](../tools/endpush.inc) commits the game's library
   packets before scratch reuse. [RibbonPacket](../tools/sparks.inc)
   handles consecutive triangle arrays. Other commands use the ordered decoder.
2. **Submit in order.** In `work/runtime/gpu/render_thread.cpp`,
   [queue.inc](../tools/queue.inc) can append quads or triangles to a list of the same primitive
   when the state and resources still match. The queue owns the copied
   vertices so the game can reuse its memory.
3. **Bind the GPU state.** In `work/switch/deko.cpp`,
   [render_cache.h](../tools/render_cache.h) checks the vertex layout,
   shaders and state before reusing bindings. A texture write can force a
   second check in the same frame.
4. **Check the shadow.** [depth_bias.h](../tools/depth_bias.h) supplies the
   polygon offset calculation. The threaded test checks the caster and
   receiver pair. The CPU rasterizer checks the resulting darkened and
   occluded fragments.

The generated game hooks live in `work/src/`. The PC-only source
adaptations live in `work/test/`. The original [upstream
checkouts](../NOTICE.md) stay separate under `refs/`.

## Run the checks

The [platform test](../tests/platform.py) runs without the game after
source preparation. The remaining commands assume you have completed
the [local build](BUILD.md#build-and-verify) with your own game.

Use PowerShell at the repository root and fresh names for each run.
The PC harness uses scripted controls and opens no audio output device.

### Compile the test tools

```powershell
$env:PATH = "C:/Strawberry/c/bin;" + $env:PATH
py -3.12 -B tools/build.py --test-build --jobs 6
py -3.12 -B tests/resource_checks.py
py -3.12 -B tests/identity.py identity01
py -3.12 -B tests/presentation.py
py -3.12 -B tests/forwarder.py
py -3.12 -B tests/dynamic.py
py -3.12 -B tests/geometry.py
py -3.12 -B tests/cores.py
py -3.12 -B tests/gpu03.py
py -3.12 -B tests/producer03.py
py -3.12 -B tests/layout03.py
py -3.12 -B tests/streams04.py
py -3.12 -B tests/gpu04.py
py -3.12 -B tests/point04.py
py -3.12 -B tests/occlusion05.py
py -3.12 -B tests/submit05.py
py -3.12 -B tests/texture05.py
py -3.12 -B tests/upload05.py
py -3.12 -B tests/texture_samples.py
py -3.12 -B tests/device_ref06.py
py -3.12 -B tests/queue06.py
py -3.12 -B tests/vertex06.py
py -3.12 -B tests/texture06.py
py -3.12 -B tests/timing06.py
py -3.12 -B tests/math07.py
py -3.12 -B tests/geometry07.py
py -3.12 -B tests/geometry08.py --bench
py -3.12 -B tests/uv09.py --bench
py -3.12 -B tests/stack10.py --bench
py -3.12 -B tests/gpu10.py
py -3.12 -B tests/draw11.py
py -3.12 -B tests/queue11.py
py -3.12 -B tests/gpu11.py
py -3.12 -B tests/traverse11.py
py -3.12 -B tests/tour11.py
py -3.12 -B tests/bind12.py
py -3.12 -B tests/dispatch12.py
py -3.12 -B tests/emit12.py
py -3.12 -B tests/geometry12.py
py -3.12 -B tests/gpu12.py
py -3.12 -B tests/long12.py
py -3.12 -B tests/queue12.py
py -3.12 -B tests/draw13.py
py -3.12 -B tests/equal13.py
py -3.12 -B tests/geometry13.py
py -3.12 -B tests/sampler14.py
py -3.12 -B tests/geometry14.py
py -3.12 -B tests/logic14.py
py -3.12 -B tests/queue14.py
py -3.12 -B tests/gpu14.py
py -3.12 -B tests/gpu13.py
py -3.12 -B tests/late13.py
py -3.12 -B tests/queue13.py
py -3.12 -B tests/queue07.py
py -3.12 -B tests/gpu07.py
```

The Windows resource test injects allocation and thread startup failures and checks
surface replacement with a simulated GPU queue. Run the Switch build separately to
check actual GPU behavior.

The identity test checks the supported executable and rejects modified,
truncated and missing inputs.

### Check memory, depth and quad submission

```powershell
g++ -std=c++20 -O2 -Iwork/runtime -Iwork/generated tests/mirror.cpp -o build/smoke/mirror.exe
build/smoke/mirror.exe
g++ -std=c++20 -O2 -Iwork/runtime tests/depth_bias.cpp -o build/smoke/depth_bias.exe
build/smoke/depth_bias.exe
$env:THPS_VERIFY_QUADS = "1"
$env:THPS_VERIFY_STATE = "1"
build/smoke/smoke.exe --particles
Remove-Item Env:THPS_VERIFY_QUADS
Remove-Item Env:THPS_VERIFY_STATE
```

[Particle cases](../tests/particles.inc) cover packet boundaries, state
changes and reuse of the header ring. [Header checks](../tests/headers.inc)
compare the resource contents seen on both sides of the render queue.

### Replay College

```powershell
py -3.12 -B tests/run.py college01 --verify-state --verify-quads --verify-shadows
py -3.12 -B tests/run.py reference01 --reference --verify-shadows
py -3.12 -B tests/run.py standard01 --standard --reference --verify-shadows
```

All three runs use [the same controller script](../tests/college.txt).
The threaded run records submitted state, quad and triangle data and shader inputs.
The CPU reference run saves images in `logs/reference01/cap/`. The two
modes can advance at different speeds. Neither measures Switch frame time,
hardware image quality or sound quality.

The point test compiles the original translated routine from your private
`work/generated/` directory and compares both its memory writes and CPU
state with the native implementation. The visibility test compares the
original and fast plane loops at two optimization levels, including exact
boundary hits, exceptional values, the guest stack and per-object counters.
The stream test compares compact
messages with a full sender, including transitions to multiple streams.
Its timings are local microbenchmarks. They cannot predict a Switch frame rate.

The submission test checks last-use records across collisions and new
batches. The texture tests use the prepared deko3d functions with host
stand-ins for the GPU and upload ring. They check dirty writes, palette
changes and layout transitions. The upload test compares compressed
bytes with the original decoder and forces a ring stall to exercise
the snapshot fallback.

### Check the Switch build

Use application mode and stock clocks. In the log, confirm that the title,
render and service lines show cores 1, 2 and 0 respectively. A refused
mask or unavailable layout means the requested split was not confirmed.
For a comparison set `core_layout = false` and restart with everything
else unchanged. Repeat the same College approach to the trees and compare
draw counts, frame times and long gaps in the ten-second reports.

Check sparks in a sustained grind such as a 50-50. A boardslide can
disable sparks. Check the blood setting and try a head impact with a
fall animation that emits blood. Both depend on the original game logic.
The PC packet tests cover the mapped EndPush, including a split ribbon,
buffer reuse and invalid ends. They cannot confirm final Switch pixels.

### Compare busy scenes on Switch

Use the same route, camera, stock clocks and warmed shaders. Save
`logs/thps4.log` from each run. Check the startup version and thread
placement, then compare frame pacing alongside draw counts.

- `cpu: title between frame waits` reports elapsed time outside the final
  frame wait, including recording, other waits and scheduling delays.
  Each window covers 600 presents and omits the first missing interval.
  The budget is one frame at 60 Hz. State and geometry costs are samples.
- `cpu: title mean` compares draw counts and draw capture time for all
  measured frames against just those over budget in the same window.
  Draw capture is part of the title time. Ignore the late averages if
  the over-budget frame count is zero.
- `cpu: screen acquire` separates screen and queue slot waits from sampled
  render work. Screen timings use milliseconds per frame. Draw timings
  use nanoseconds per sampled draw. The render window spans about ten
  seconds and may cross the boundary of a title window.
- `cpu: full signatures reused` shows how many eligible texture bytes
  matched a snapshot. Set `texture_compare = false` and restart to
  repeat the route with the original hash path. Snapshot allocation
  failure also falls back to hashing.

Both threads sample about one draw in 128. For a separate diagnostic run,
`gpu_draw_times = true` times every draw on the render thread and adds
overhead. The threads overlap, so adding their times would double-count
part of the frame. The optional PC test `py -3.12 -B tests/vertex06.py --bench`
compares capture and replay costs on the host CPU only. Use
`py -3.12 -B tests/math07.py --bench` to time the matrix and camera
paths after checking equivalence. The geometry test exercises the Switch
index loop with equivalent unsigned SSE operations on PC. A Switch run
is still required to measure NEON performance.

### Static geometry in 0.8

The game thread compares the full referenced byte range before reusing
vertices or 16-bit indices. It can append to the snapshot while the render
thread reads the old prefix. Reset waits for all referencing batches to
finish. Each deko3d upload slot has its own copy in the tail of the existing
upload buffer. The next frame using that slot waits on its fence first.
Partial submits flush newly appended bytes. A generation mismatch within a
slot or a busy upload buffer falls back to regular uploads.

The host geometry test exercises mutation, overlapping frames, fences and
partial flushes using a mock buffer. Its optional benchmark measures CPU work
on the host. The threaded replay with --verify-state independently compares
cached geometry with the bytes at capture time. On Switch, the static vertex
bindings line counts bytes bound from the slot, including indices. The first
use can still require a copy. Check frame pacing and GPU times separately.

### San Francisco in 0.9

Run the city route in a fresh test folder. It uses the game's unlock
menu on a disposable host profile and enters Free Skate. The script
checks both level files and a sustained run of nonempty frames including
a dense stretch of draw calls. The reference run saves sampled images.

```powershell
py -3.12 -B tests/run.py sf09 --san-francisco --verify-state --verify-quads --verify-shadows
py -3.12 -B tests/run.py sfref09 --san-francisco --reference --verify-shadows
```

The queue test compares register updates against a full scan at field
boundaries and across mixed writes. The UV benchmark repeats a small
immutable mesh on the host. A new geometry generation, offset or vertex
count makes the renderer check the data again. Texture transforms and
generated coordinates are checked on every draw. Use the same camera
route and clocks to measure the effect on a console.

### Draw processing in 0.10

The stack test runs each selected sequence twice using the original and
grouped code from your own generated files. It checks the call destination,
registers, return address and memory on both sides of guest address window
boundaries. The benchmark covers only the stack work. A direct call still
enters the same function.

The renderer checks all input matrices, the viewport and the target dimensions
before reusing transformed values. This CPU cache contains no GPU addresses.
Switching upload slots still follows the normal constant buffer path.
A texture change can also leave the full pixel shader key unchanged.
The GPU test checks every byte of the transform output and covers changed
shader keys and missing modules. Use the San Francisco route above for
the game test and compare runs at matching clock speeds on the console.

### All nine levels in 0.11

Run the game in the silent host harness. Use a new tag for each run.

```powershell
py -3.12 -B tests/run.py tour11 --all-levels --verify-state --verify-quads --verify-shadows
py -3.12 -B tests/run.py images11 --all-levels --reference --verify-shadows
```

The pad script enters Free Skate and visits College, San Francisco,
Alcatraz, Kona, Shipyard, London, Zoo, Carnival and Chicago in one process.
Each stop requires complete scene, base, pedestrian and collision archive
reads in order within each file. The test checks draw progress over the
same interval after loading each level. The threaded run samples shader
inputs on every draw. The reference run checks a nonempty capture per
level. Shadow evidence is checked across the run as a whole.

Keep the separate College and dense city routes. The tour does not cover
all missions or camera angles. Host CPU timings from the snippet tests
help isolate changes. Only measurements on a Switch can establish console
frame times. For repeatable comparisons keep the route, clocks, aspect
ratio and shader cache the same between builds.

### Frame pacing and the second route in 0.12

```powershell
py -3.12 -B tests/run.py parks12 --extended --verify-state --verify-quads --verify-shadows
py -3.12 -B tests/run.py frames12 --extended --reference --verify-shadows
```

The longer route changes the turns and tricks and extends the checked
interval at each park from 420 to 1020 frames. Run both routes. The checks
cover the same archives and draw progress, not every goal in Career.
The platform test exercises all three controller shortcut states, stick
release, interval history and HUD drawing at both output sizes.

The bind, geometry and emit tests compare the generated operations with
their unmodified counterparts, including memory aliases and address
boundaries. The dispatch test checks empty and populated continuation
tables. The GPU and queue tests compare state changes, delta packets and
cache invalidation. Benchmark timings printed by these host checks only
describe the local compiler and machine.

### Check CPU work in 0.26

Run these checks after source preparation.

```powershell
py -3.12 -B tests/address26.py
py -3.12 -B tests/bind26.py
py -3.12 -B tests/state26.py
py -3.12 -B tests/deko26.py
```

The address test compares the complete 32-bit address space against
the original mirror rules. Each byte of the lookup table adds a bank
offset in units of 64 MiB. The offsets only affect host memory accesses.
Pointers held by guest code stay unchanged. Define
`THPS_REFERENCE_ADDRESS26` for a build with the original translation.
Compare warm runs on the same camera route and clocks. A table lookup
trades arithmetic for a data load, so an instruction count alone cannot
predict the change in frame time.

The stream test covers overlapping resource headers, the guest stack
and the last release of a buffer. The state test compares packet bytes
for every dirty mask of the pixel constants. The deko probe checks
depth-target collisions and compares the complete constant block after
changes to live texture headers. On Switch, watch for missing textures
and shadows during stance changes, level changes and replays.

### Check CPU work in 0.25

After preparing the source, run the following probes from the project root.

```powershell
py -3.12 -B tests/scene23.py
py -3.12 -B tests/mesh25.py
py -3.12 -B tests/queue25.py
py -3.12 -B tests/deko25.py
```

The sphere probe compares registers and guest memory across all eight x87
stack positions. The TOP=0 path retains its fixed offsets. Other positions
can reuse the rounded projection and write the final stack slots once.
The mesh probe replays matching live buffers and checks mutations. The
queue probe checks overlapping updates and command boundaries. The deko3d
probe compares constant bytes across changes to texture coordinates,
camera, viewport, shader type and scratch storage. Timings refer to each
isolated host workload. Use the park routes below to exercise real draws
and the [CPU report](CPU.md) for measurements on a Switch.

### Check dense scenes across all parks

Run both direct routes for any park. Use a different output tag for each
run. The codes, in menu order, are `sch sf2 alc kon jnk lon zoo cnv hof`.

```powershell
py -3.12 -B tests/parks24.py
py -3.12 -B tests/parks24.py kona24a kon a
py -3.12 -B tests/parks24.py shipyard24b jnk b
py -3.12 -B tests/headers24.py
py -3.12 -B tests/marks24.py
py -3.12 -B tests/span24.py
py -3.12 -B tests/blend24.py
```

The first command tests the inputs and rejects incomplete and delayed
loads. The direct runs use a fresh profile and wait for all four archives
before accepting the measured intervals. The routes differ in the first
turns and trigger timing. Compare the same inputs across builds. The
number of draws is a workload indicator. Scripted turns can still end
at different positions, so host runtimes do not predict Switch FPS.

The palette and target probes change each live byte, including mutations
without rebinding. The geometry test checks the 24-byte vertex layout
against the general bounds calculation. The marks test compares the
order of resource updates across batch boundaries.

For the fullscreen blend the title still waits for the render worker.
Only a confirmed source and a matching live deko3d target may replace
the GPU idle with a barrier and an ordered submission. Exposed fences,
reports, outstanding late copies and uncertain targets keep a full wait.
The next ordinary wait still requires GPU completion. Check
`verified blend24` in the PC log for eligibility. Only the Switch log
can confirm the deko3d submission. The host backend cannot test GPU
completion or measure the device frame time.

### Checking London and the 0.23 CPU paths

Use the same prepared host build and extracted game as the other replay
checks. Each replay folder must be new.

```powershell
py -3.12 -B tests/london23.py london23
py -3.12 -B tests/packet23.py
py -3.12 -B tests/state23.py
py -3.12 -B tests/scene23.py
py -3.12 -B tests/visibility23.py
py -3.12 -B tests/material23.py
```

The London route loads the park directly from Free Skate and checks
archive reads, draw density, frame continuity, state replay and the
threaded shadow pair. Its stick and trigger inputs are scripted. Use
the separate revert tour to check the actual projection events.

The packet probe compares stream and index data with the separate
descriptor path, including sparse gathers and edited buffers. The state
probe exercises unmarked register changes. The scene and visibility
probes check CPU state, clipping boundaries and guest writes against
the original code. The material probe covers signed colour indices
and address translation at memory bank boundaries.

For performance comparisons on a Switch, use the same London route
and stock clocks. Compare both the game thread budget counters and
the gaps between presents. A late game thread frame can be absorbed
by queued work. The host route does not measure Switch frame time.

### Checking the 0.22 graphics handoff

Run after preparing the host tests and building the Switch target.

```powershell
py -3.12 -B tests/shader22.py
py -3.12 -B tests/use22.py
py -3.12 -B tests/queue13.py
py -3.12 -B tests/texmap22.py
py -3.12 -B tests/texture05.py
py -3.12 -B tests/bind22.py
py -3.12 -B tests/capture22.py
py -3.12 -B tests/run.py handoff22 --revert-tour --verify-state --verify-quads --verify-shadows
py -3.12 -B tests/run.py parks22 --sweep --verify-state --verify-quads --verify-shadows
```

The first test compares both shader bind routines to the translation,
including callbacks that change the guest stack. The resource test
checks last-use fences across collisions and 64-bit batch numbers.
The queue test replays every pair of four-stage binding masks, including
removal and revival of the same texture. Verify-state compares the
resolved bytes against the guest for every live header on both routes.

The deko tests exercise cache retirement, descriptor changes and sampler
selection on the host. The geometry test compares full snapshots after
edits. A Switch run at stock clocks is still needed to measure CPU time.
Use the same park and camera path, include stance changes, and keep the
shader cache, filtering and display mode identical between builds.

### Checking the 0.21 guest code

Run these checks after building the Switch target. Put devkitA64's
bin directory and the host compiler on PATH. The final command also
accepts an explicit path to aarch64-none-elf-g++ as its argument.

```powershell
py -3.12 -B tests/guest21.py
py -3.12 -B tests/pack21.py
py -3.12 -B tests/stack10.py
py -3.12 -B tests/bits21.py
py -3.12 -B tests/ge21.py
py -3.12 -B tests/state21.py
py -3.12 -B tests/dup21.py
```

The dispatch test reads the real ELF symbols and the NRO table. Ordinary
weak entries share their implementation address. Strong replacements
keep a separate address. The Windows harness uses its own bindings.

Preparation keeps the pre-batch units in `work/generated`. Both targets
compile the packed copies in `work/packed21`. The stack test reconstructs
the original operations and checks memory around guest mapping boundaries.
The bitstream and matrix tests compare register and memory results,
including calls back into the guest. The state test checks field ranges,
reset and resource ownership. The duplicate experiment preprocesses the
Switch units and times forced forwarding on the host. That experiment
does not change the shipping entries.

For route comparisons, repeat the `--revert-tour`, `--sweep` and
reference renderer checks. Use the same clocks and route on the Switch.
Host timings and instruction counts alone cannot predict frame time.

### Checking the 0.20 CPU changes

After preparation, compare guest visibility, projection and draw data
against the original operations. Use a normal build for performance
tests. Run these checks with the host compiler on PATH.

```powershell
py -3.12 -B tests/traverse11.py
py -3.12 -B tests/math07.py
py -3.12 -B tests/geometry13.py
py -3.12 -B tests/emit15.py
py -3.12 -B tests/planes20.py
py -3.12 -B tests/geometry20.py
py -3.12 -B tests/gpu20.py
py -3.12 -B tests/uv20.py
py -3.12 -B tests/queue20.py
```

The traversal test covers short lists, long lists, address boundaries
and changes to a prefetched node. Visibility retains the original plane
order and comparison. The renderer tests exercise changed bytes, cache
collisions and remapped resources. Compare the same route at stock
clocks on a Switch, including moving ZR presses. See the
[CPU report](CPU.md) for comparing both sides of the input mark.

### Checking the 0.19 CPU changes

See [CPU diagnostics](CPU.md) and [optional PGO](PGO.md). Run these after
the normal Switch build. The sampler test checks synthetic samples against
the actual NRO and ELF. The queue tests check delayed replay, changed
headers, independent ownership of strip vertices and contention.

```powershell
py -3.12 -B tests/lock19.py
py -3.12 -B tests/state19.py
py -3.12 -B tests/hybrid19.py
py -3.12 -B tests/compare19.py
py -3.12 -B tests/profiler19.py
py -3.12 -B tests/pgo19.py
py -3.12 -B tests/pgo_float19.py
```

Keep `draw_copy` on. The new path copies input into batch storage before
returning. Guest callers can reuse that memory immediately. The static
geometry cache retains its full byte comparison.

### Checking the 0.18 movie fit

After preparation, run the first check below. The second also needs
the PC smoke build, game files and a fresh log directory name.

```powershell
py -3.12 -B tests/movie18.py
py -3.12 -B tests/movie_boot18.py movies
```

The first check exercises the actual draw hook, both video sizes and
unrelated draws. The second plays the boot sequence with silent output
in both aspect modes. It checks the logo pixels in reference captures,
the movie vertices and the return to a full-width scene.

The XDK 4928 movie player clears the target to black and submits a
640x480 strip even for 448-line video. The port treats encoded pixels
as square. It changes only that strip's positions in a temporary copy.
The half-texel coordinates, decoder, audio and 3D camera stay intact.
On Switch, check the logos, full movie playback with sound, skip and
the return to the menu. The PC renderer cannot verify display timing
or audio synchronization on hardware.

### Checking the 0.17 draw path

Run these in the prepared tree after building the host tests.

```powershell
py -3.12 -B tests/pair17.py
py -3.12 -B tests/batches17.py
py -3.12 -B tests/scene17.py
py -3.12 -B tests/traverse11.py
py -3.12 -B tests/queue17.py
py -3.12 -B tests/gpu17.py
py -3.12 -B tests/run.py tour17 --revert-tour --verify-state --verify-quads --verify-shadows
py -3.12 -B tests/run.py sweep17 --sweep --verify-state --verify-quads --verify-shadows
```

The pair probe compares the two original XDK entries with the combined
call, including changes made during command processing. The scene tests
exercise the actual thread stack range and both Xbox memory aliases.
Queue tests compare packet bytes and replayed state. The texture test
includes positive hits, collisions, removals and a full target reset.

On the PC, inspect the verified route logs for `inline17:`. Each line
reports a complete textured triangle list that bypassed the temporary
vertex ring. Its bytes still travel with the draw command. The queue
checker compares them at input assembly. This diagnostic is excluded
from the Switch build.

Compare identical camera lines on a stock Switch with L3 + R3 pressed
twice, especially turns among trees, repeated ZR presses and late parks.
Look for frame spikes, missing textures, trails and projected shadows.
Host microbenchmarks isolate CPU paths. They cannot measure console FPS.

### Checking a stance change in 0.16

```powershell
py -3.12 -B tests/idle15.py
py -3.12 -B tests/compact15.py
py -3.12 -B tests/queue15.py
py -3.12 -B tests/gpu15.py
py -3.12 -B tests/emit15.py
py -3.12 -B tests/logic15.py
py -3.12 -B tests/scratch16.py
py -3.12 -B tests/revert15.py stance16
py -3.12 -B tests/revert15.py city16 --san-francisco
py -3.12 -B tests/run.py tour16 --revert-tour --verify-state --verify-quads --verify-shadows
```

Run these after preparing the game and building the host test program.
Use a new run name for each check. Each paired route runs three ways.
A straight coast is the control. A right trigger press exercises projection
with the new guard, then repeats with the original waits forced on the host.
The final route presses the trigger several times per park and checks
for actual projection activity in each. The headless backend can count
synchronization requests but cannot time the console GPU.

The guard verifies the guest call chain and the format-only descriptor.
The render thread requires an unfenced initial state and clear immediately
after a present. Draws, copies and every other queue prefix keep the wait.
The constructor, destructor and projection functions are checked at source
preparation. The scratch test compares mapped fills against REP STOSD,
including reversed, unaligned and bank-crossing destinations.

- `idle15.py` checks the first wait, every command type, fences and
  intervening submissions. `queue15.py` exercises the worker under
  contention, including shutdown and wakeups.
- `compact15.py` checks surface and shader references after batch growth.
  `queue14.py` covers short strips and exact index limits.
- `gpu15.py` checks vertex program register uploads, including mode
  transitions and hooks. `emit15.py` compares projection and the box
  caller with their translations. `logic15.py` checks the CPU state,
  callbacks and writes of segment-triangle tests.

### Investigating a busy frame in 0.14

Check the three thread placement messages in the log. Compare the same
route, clock settings and camera direction after warming the shader cache.
Keep loading screens and the first shader compile separate. The title
window covers the time after the previous frame wait through the next
submission. The renderer and GPU overlap that interval. Adding their
times double counts work. The two CPU reports and the display report
can cover different sets of frames.

- `sampler14.py` tests collisions and exhaustion with a descriptor encoder
  double. The cache compares the full deko3d encoding. Bytes between
  fields of the input structure must not select a different slot. At a
  rollover a full barrier protects old reads. Presentation slots survive,
  all stage memos expire, and the next draw invalidates descriptor caches
  after writing the new entries. Check the sampler slot and roll counts
  over repeated level changes and compare shadow edges and texture filters.
- `texture05.py` checks empty stages, the three dummy texture kinds, live
  rebinds, header edits and palette changes. The hit rate now covers bound
  stages only. The log lists skipped empty stages separately. Texture data
  comparisons retain their original coverage and frequency.
- `gpu14.py` checks fixed-function uniform ranges against generated shader
  reads. Custom shader hooks retain the full block. The binding size and
  reserved GPU range stay the same.
- `geometry14.py` checks guest state and stack access in the material
  dispatcher. `logic14.py` compares animation key scans, including the
  path for unusual stacks and overlapping data. No keys cross a frame.
- `queue14.py` compares index bounds while populating immutable entries.
  `queue06.py` exercises the live queue with sleepers, busy periods,
  out-of-order wait targets, a spurious notification and shutdown.
- `platform.py` exercises the Switch file path on a Windows host. Repeated
  parallel reads previously failed intermittently on this host. Two shared
  scratch blocks cover simultaneous transfers. Additional readers own
  private storage for the duration of the call.

### Early turns and busy views in 0.13

```powershell
py -3.12 -B tests/run.py turn13 --sweep --verify-state --verify-quads --verify-shadows
py -3.12 -B tests/run.py images13 --sweep --reference --verify-shadows
```

The third route changes the first turn on each level and makes several
direction changes while charging jumps. It uses the same menu sequence,
archive read checks and 1020-frame interval per park as --extended.
For each route, subtract consecutive draw totals 60 frames apart inside
each active interval. Record the highest value and the frame where it
started. Compare Alcatraz and the later levels individually. A different
camera angle or collision can change the workload even with the same
inputs. A draw count alone cannot establish a performance improvement.

The new probes check split argument reads, full snapshot equality, sphere
transforms, texture replay and the lifetime of constant uploads. The CPU
upload pointer is reused only for cached memory within one slot generation.
Use the [diagnostics](BUILD.md#diagnostics) on a stock Switch to check
the frame graph at busy corners. Capture both logs after a warm run and
note the park and nearby landmark when reporting a slowdown.

### Check shaders

```powershell
py -3.12 -B tests/collect.py cache01 college01
py -3.12 -B tools/stage.py --name cached01 --cache logs/cache01/shadercache
py -3.12 -B tools/stage.py --check --name cached01 --cache logs/cache01/shadercache
```

To include brief transitions in the cache, set `$env:THPS_ALL_DRAWS = "1"`
before a threaded run and clear it afterwards with
`Remove-Item Env:THPS_ALL_DRAWS`. This increases work only on the PC.
The shader check compiles the samples from the threaded run. Staging
copies those results into a new local SD folder. Other levels or effects
can still require first-use compilation. Keep the generated cache private.
