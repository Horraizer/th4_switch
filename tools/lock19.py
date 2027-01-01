"""Keep the D3D declaration, instance and all guards on one mutex type."""
FILES = {
    "xdk/d3d8.h": (
        ('#include <mutex>', '#include "xdk/lock19.h"', 1),
        ("std::recursive_mutex& Lock();", "DeviceLock19& Lock();", 1),
    ),
    "xdk/d3d8.cpp": (
        ("std::recursive_mutex g_lock;", "DeviceLock19 g_lock;", 1),
        ("std::recursive_mutex& Lock() { return g_lock; }",
         "DeviceLock19& Lock() { return g_lock; }", 1),
        ("std::lock_guard<std::recursive_mutex> lock(g_lock);",
         "std::lock_guard lock(g_lock);", 48),
    ),
}


def runtime(path, text, edit):
    if path not in FILES:
        return text
    changes = FILES[path]
    if path.endswith(".cpp") and text.count("g_lock") != 50:
        raise ValueError("Recheck D3D lock users")
    if all(text.count(new) == count and old not in text for old, new, count in changes):
        return text
    for old, new, count in changes:
        if text.count(old) != count or new in text:
            raise ValueError("Recheck D3D lock in " + path)
        text = edit(text, old, new)
    return text
