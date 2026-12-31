"""Translate linked ARM weak aliases to COFF fallbacks for the silent PC test."""
from pathlib import Path
import re
import os
root = Path(__file__).resolve().parents[1]
os.chdir(root)
nm = Path("logs/nm.txt").read_text("ascii")
entries = re.findall(r"^[0-9a-f]+ ([TW]) (sub_[0-9A-F]{8})$", nm, re.M)
assert len(entries) == len(set(s for k, s in entries)) == 8950
out = ['#include "cpu/x86_ops.h"']
for kind, name in entries:
    # The silent test build interposes SetScreen to verify both camera modes.
    if kind == "W" and name != "sub_0003BD50":
        out += [f"X86_EXTERN_FUNC(__imp__{name});", f"X86_FUNC({name}) {{ __imp__{name}(ctx, base); }}"]
Path("work/aliases.cpp").write_text("\n".join(out) + "\n", encoding="ascii")
print("ARM to COFF guest aliases", len(out) // 2)
