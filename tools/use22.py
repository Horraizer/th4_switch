"""Keep a second last-use stamp when two resource headers share a slot."""

OLD = """    struct UseSlot {
        uint32_t key = 0;
        uint64_t batch = 0;
    };
    std::array<UseSlot, 4096> recent_uses_{};"""
NEW = """    struct UseSlot {
        uint32_t key = 0, second = 0;
        uint64_t batch = 0, other = 0;
    };
    static_assert(sizeof(UseSlot) == 24);
    std::array<UseSlot, 8192> recent_uses_{};
    static size_t UseIndex(uint32_t header) { return (header * 2654435761u) >> 19; }"""
HIT = """        UseSlot& r = recent_uses_[RecentSlot(header)];
        if (r.key != header) {
            if (r.key) last_use_[r.key] = r.batch;  // pushed out of its slot: kept in the map
            r.key = header;
        }
        r.batch = cur_->id;"""
PAIR = """        UseSlot& r = recent_uses_[UseIndex(header)];
        if (r.key != header) {
            // Promote a second-way hit without spilling. Preserve the
            // last batch of a displaced resource before reusing the slot.
            if (r.second && r.second != header) last_use_[r.second] = r.other;
            r.second = r.key;
            r.other = r.batch;
            r.key = header;
        }
        r.batch = cur_->id;"""
LOOK = """        const UseSlot& r = recent_uses_[RecentSlot(header)];
        if (r.key == header) return r.batch;"""
BOTH = """        const UseSlot& r = recent_uses_[UseIndex(header)];
        if (r.key == header) return r.batch;
        if (r.second == header) return r.other;"""

OPS = ((OLD, NEW), (LOOK, BOTH), (HIT, PAIR))


def runtime(path, source, edit):
    if path != "gpu/render_thread.cpp":
        return source
    applied = NEW in source
    for a, b in OPS:
        if (source.count(a), source.count(b)) != (int(not applied), int(applied)):
            raise ValueError("Recheck resource use slots")
        if not applied:
            source = edit(source, a, b)
    return source
