"""Exact two-word geometry lookup and bounded, balanced SIMD comparisons."""

PROBE = """        if (slot->size && (slot->from != from || slot->size != key)) slot = &bucket[1];
        if (slot->size) {"""
PACKED = """        // Compare the complete address and typed size together. Use native
        // word order on both sides and allow unaligned entries.
        static_assert(offsetof(Entry, from) == 0 && offsetof(Entry, size) == sizeof(uint32_t));
        const uint32_t words[2] = {from, key};
        const auto matches = [&](const Entry& e) {
            return !std::memcmp(&e, words, sizeof(words));
        };
        bool hit = matches(*slot);
        if (!hit && slot->size) {
            slot = &bucket[1];
            hit = matches(*slot);
        }
        if (hit) {"""
RECHECK = """            if (slot->from != from || slot->size != key ||
                !"""
CHECK = "            if (!"
PAD = """        } else {
            const uint32_t padded = (size + 15) & ~15u;"""
EMPTY = PAD.replace("            const", "            if (slot->size) return false;\n            const")

BULK = "        if (bulk && !SnapshotEqual(a, b, bulk)) return false;"
TREE = """        // Without these grouping hints GCC turns the seven vector ORs
        // into a single dependency chain. Keep the 128-byte early exit.
        const auto join = [](V x, V y) {
#if defined(__GNUC__) && !defined(__clang__) && __GNUC__ >= 12
            return __builtin_assoc_barrier(x | y);
#else
            return x | y;
#endif
        };
        for (uint32_t i = 0; i < bulk; i += 128) {
            const V x = join(join(diff(i), diff(i+16)), join(diff(i+32), diff(i+48)));
            const V y = join(join(diff(i+64), diff(i+80)), join(diff(i+96), diff(i+112)));
            const V z = x | y;
            if (z[0] | z[1]) return false;
        }"""
TAIL = "diff(bulk+32) | diff(bulk+48) | diff(n-48) | diff(n-64)"
END = "join(join(diff(bulk+32), diff(bulk+48)), join(diff(n-48), diff(n-64)))"


def change(text, pairs, edit):
    old = all(text.count(a) == 1 and b not in text for a, b in pairs)
    new = all(text.count(b) == 1 and a not in text for a, b in pairs)
    if old == new:
        raise ValueError("Recheck geometry capture22 anchors")
    if old:
        for a, b in pairs:
            text = edit(text, a, b)
    return text


def bulk(helper):
    return change(helper, [(BULK, TREE), (TAIL, END)], str.replace)


def lookup(text, edit):
    entry = "struct Entry { uint32_t from, size, at; uint16_t lo, hi; };"
    if text.count(entry) != 1:
        raise ValueError("Recheck packed geometry entry")
    name = "GeometryEqual20" if "GeometryEqual20(" in text else "SnapshotEqual"
    call = name + "(store_->bytes + slot->at, src, size)) return false;"
    return change(text, [(PROBE, PACKED), (RECHECK + call, CHECK + call),
                         (PAD, EMPTY)], edit)
