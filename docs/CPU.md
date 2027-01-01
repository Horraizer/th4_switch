[THPS4 Switch](../README.md) / [Development](DEVELOPMENT.md) / CPU

# Checking CPU time on Switch

Use the ordinary NRO at stock clocks. The default remains
`core_layout = true` with sampling off. A regular update needs only
`switch/thps4-nx/THPS4.nro`. Keep your shader cache and existing settings.

## Find expensive functions

Keep the exact `build/nx/thps4.elf` from that NRO build. Set
`profile = true` in `switch/thps4-nx/thps4-settings.toml` and restart.
Use an area where frame time rises, then ride through the same area again
with several spaced-out ZR presses. Exit normally. Turn profiling off for
normal play and performance comparisons.

The sampler starts after boot. It requests one sample per millisecond
for the title and render threads and writes up to five minutes to a new
`logs/cpu-NN.bin`. It uses the first available number from 00 through 99.
Move old captures off the card to free slots if necessary. Copy the file
and `logs/thps4.log` from the same session. Check for missing samples and
the final saved message. A forced exit can lose the tail of a session.

```powershell
py -3.12 -B tools/cpu_report.py out/cpu-00.bin --start 30 --stop 90
py -3.12 -B tools/cpu_report.py out/cpu-00.bin --before-rt
py -3.12 -B tools/cpu_report.py out/cpu-00.bin --after-rt
```

Use `--elf path/to/thps4.elf` for an archived executable. The tool requires
the matching ELF build ID and devkitA64 binutils. Times are seconds from
the start of sampling. Shares are per thread and **include waits**. The
sampler and SD writes also cost time. Compare the 350 ms before a player-one
right-trigger press with the first 350 ms starting at the mark. The
filters apply to sample time. Each sample counts once per report, even
for overlapping windows. Space presses at least 700 ms apart to keep
the two sets separate. The tool uses objdump to identify the system
call in the libnx synchronization stub. The mark tracks input. The game decides whether Switch/Revert actually starts. Sample
counts can vary with scheduling. A high share in a wait needs the
other thread's profile and the frame log for interpretation.

## Compare core placement

Use the same NRO, controls, clock settings, camera, route and display mode.
Warm the shaders. Keep `profile` and `gpu_draw_times` off. Run with
`core_layout = true`, then restart with `core_layout = false`. Copy each
`logs/thps4.log` before the next run. The latter setting leaves render
and service placement to the platform. Xbox threads still share core 1
to keep priority ordering. Compare complete ten-second windows of the
same scene. Exclude menus, loading screens, HOME and shader compilation.

```powershell
py -3.12 -B tools/compare_cores.py out/pinned.log out/inherited.log --start 60 --stop 120
```

The interval selects reports by log timestamp. The tool compares build ID,
logged settings, actual masks, display, warm-up and draw counts. Repeat in
reverse order and compare the proportion of frames over 18 ms as well
as FPS. Matching draw counts do not establish an identical route or clocks.

[Guest branch training](PGO.md) uses a separate diagnostic NRO. A training
run does not measure normal frame times.
