"""Track resource use once per binding change within a batch."""


def runtime(path, source, edit):
    if path != "gpu/render_thread.cpp":
        return source
    a = source.index("        std::array<uint32_t, 26> used;", source.index("    void TrackDraw("))
    b = source.index("        Written(s.rt);", a)
    source = edit(source, "the resources the last draw marked used, in batch used_batch_",
                  "bindings already marked in batch used_batch_")
    return edit(source, source[a:b], """        // Nonzero cached handles have already been marked in this batch.
        // Evicted UseSlot entries retain their batch in last_use_.
        if (used_batch_ != cur_->id) {
            used_.fill(0);
            used_batch_ = cur_->id;
        }
        auto mark = [&](size_t i, uint32_t h) {
            if (used_[i] != h) {
                used_[i] = h;
                Use(h);
            }
        };
        for (size_t i = 0; i < 4; ++i) {
            mark(i, s.textures[i]);
            mark(4 + i, s.palettes[i]);
        }
        mark(8, s.streams[0].vb);
        // SendState checks all trailing streams on every untracked draw.
        // Leaving a previously marked handle cached is safe until NewBatch.
        if (!compact_streams_ || g_track_state)
            for (size_t i = 1; i < 16; ++i) mark(8 + i, s.streams[i].vb);
        mark(24, s.rt.header);
        mark(25, s.zs.header);
""")
