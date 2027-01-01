# Optional Switch guest branch profiling

The default THPS_PGO=off build remains the release baseline. Use only a
private prepared checkout, devkitA64 16.1.0, MSYS Ninja and Release flags.
Run py -3.12 -B tests/pgo19.py from the root first. Start a fresh session
for 0.21. The generated units now build from work/packed21 and the
profile identity includes the guest entry header. In MSYS Bash run

    export DEVKITPRO=/opt/devkitpro
    export PATH=$DEVKITPRO/devkitA64/bin:$DEVKITPRO/tools/bin:$PATH
    cmake -S . -B build/nx-pgo -G Ninja -DCMAKE_TOOLCHAIN_FILE=$DEVKITPRO/cmake/Switch.cmake -DCMAKE_BUILD_TYPE=Release -DTHPS_PGO=generate
    ninja -C build/nx-pgo -j1 thps4_nro

Keep this diagnostic NRO separate. Check the PGO generate line in the log.
Play representative levels and moving reverts at stock clocks, then exit
normally. During collection the counter updates and SD writes affect timing.
Every minute and on kernel shutdown the collector writes a cumulative
snapshot under sdmc:/switch/thps4-nx/pgo. Each session alternates two slots.
Copy only the latest file reported verified in the log to out/training.pgo.
Never combine checkpoints or import .tmp files. Keep snapshots private.

Use the same source tree, prepared guest and SDK. Set PY to the MSYS path
of a native Windows Python 3.12 interpreter. From the same MSYS shell run

    cmake -S . -B build/nx-use -G Ninja -DCMAKE_TOOLCHAIN_FILE=$DEVKITPRO/cmake/Switch.cmake -DCMAKE_BUILD_TYPE=Release -DTHPS_PGO=use -DTHPS_PGO_SESSION="$PWD/out/training.pgo" -DTHPS_PGO_PYTHON="$PY"
    ninja -C build/nx-use -j1 thps4_nro

The importer checks the build ID, checksum, unit names, counters and version.
It runs devkitA64 gcov-tool merge-stream in a new empty directory and checks
the files again before each build. Use trusted local snapshots only.
Recollect if inputs change. Counter corrections handle a snapshot taken
while guest threads are active. Missing profiles and CFG mismatches fail.

Unit 92 stays untrained in the use build. In the PC projection probe,
training it changed NaN payloads. The generate build still collects all
units to keep the instrumentation inventory complete. Run
`py -3.12 -B tests/pgo_float19.py` to check projection equivalence on PC.

Only guest branch probabilities guide optimization. Keep contraction off,
signed zero and the original precision controls. Before promoting a candidate
compare raw guest floats, frame outputs, gameplay state and timing against
off on identical replays and stock hardware. Reject any bit mismatch or
regression. Compiler flags and the small probe alone do not prove parity.
