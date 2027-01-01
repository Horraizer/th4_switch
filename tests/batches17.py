"""Verify complete queue audit periods on both short and multi-park routes."""
import re
from tour11 import EXTENDED


def check(text, frames, *, sweep=False, revert=False, sweep_samples=EXTENDED):
    submitted = re.findall(r"UP batches: lists (\d+), merged (\d+), ring bytes avoided (\d+)", text)
    verified = re.findall(r"verified batches: lists (\d+), calls (\d+), bytes (\d+)", text)
    periods = frames // 600
    if periods < 3 or len(submitted) < periods or len(verified) < periods:
        raise ValueError("Missing quad verification period")
    total = calls = volume = 0
    for i in range(periods):
        n, merged, size = map(int, submitted[i])
        # An entire 600-frame interval can contain disjoint lists only.
        # For the early-turn sweep allow that only inside an active park
        # window, keeping transitions and other routes strict.
        active = sweep and any(
            sample - 300 <= i * 600 and (i + 1) * 600 <= sample + 720
            for sample in sweep_samples)
        minimum = 0 if revert or active else 1
        if not minimum <= merged < n or size == 0 or (n, n-merged, size) != tuple(map(int, verified[i])):
            raise ValueError("Quad check failed in period " + str(i+1))
        total += n
        calls += n - merged
        volume += size
    if total <= calls:
        raise ValueError("No verified list merges on the route")
    return periods * 600, total, calls, volume


if __name__ == "__main__":
    def period(n, merged, size):
        return (f"UP batches: lists {n}, merged {merged}, ring bytes avoided {size}\n"
                f"verified batches: lists {n}, calls {n-merged}, bytes {size}\n")

    def reject(s, error="Quad check failed", **flags):
        try:
            check(s, 4800, **flags)
        except ValueError as exc:
            assert str(exc).startswith(error), exc
        else:
            raise AssertionError("Invalid list evidence accepted")

    menu = period(10, 3, 400)
    alone = period(11, 0, 528)
    route = menu * 6 + alone + menu
    assert check(route, 4800, sweep=True) == (4800, 81, 60, 3328)
    assert check(route, 4800, revert=True) == (4800, 81, 60, 3328)
    reject(route)
    # A direct park run uses only the first early-turn window of the tour.
    first = dict(sweep=True, sweep_samples=EXTENDED[:1])
    direct = menu * 4 + alone + menu * 3
    assert check(direct, 4800, **first) == (4800, 81, 60, 3328)
    reject(direct)
    reject(route, **first)
    reject(menu * 3 + alone + menu * 4, **first)
    reject(menu * 5 + alone + menu * 2, **first)
    reject(direct.replace("calls 11", "calls 10"), **first)
    reject(direct.replace("bytes 528", "bytes 527"), **first)
    reject(direct.replace(alone, period(0, 0, 0)), **first)
    reject(direct.replace(alone, ""), "Missing quad", **first)
    reject(menu * 7 + alone, sweep=True)
    reject(route.replace("calls 11", "calls 10"), sweep=True)
    reject(route.replace("bytes 528", "bytes 527"), sweep=True)
    reject(route.replace(alone, period(0, 0, 0)), sweep=True)
    reject(route.replace(alone, period(11, 0, 0)), sweep=True)
    reject(route.replace(alone, ""), "Missing quad", sweep=True)
    reject(alone * 8, "No verified", revert=True)
    print("PASS active disjoint lists, strict transitions, counts, bytes and route merges")
