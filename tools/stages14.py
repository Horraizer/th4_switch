"""Skip memo and guest resource work for an unbound texture stage."""

OLD = """        uint32_t header = s.textures[size_t(i)], words[5] = {};
        if (header) std::memcpy(words, kernel::HostPtr(header), sizeof(words));"""
NEW = """        const uint32_t header = s.textures[size_t(i)];
        // Draw creates a fresh DrawTextures. An empty stage always binds
        // the 2D dummy. Invalidate any live memo so the next bind rechecks.
        if (!header) {
            m.valid = false;
            stages.fmt[i] = kBgra;
            stages.view[i] = dummy_[0].desc;
            stage_img_[i] = nullptr;
            ++empty_stages_;
            continue;
        }
        uint32_t words[5];
        std::memcpy(words, kernel::HostPtr(header), sizeof(words));"""
OLD_CHECK = """            (!header || !std::memcmp(m.words, words, sizeof(words)))) {
            // Fresh DrawTextures already has the empty stage defaults.
            if (!header) {
                stages.fmt[i] = kBgra;
                stage_img_[i] = nullptr;
                stage_memo_hits_++;
                continue;
            }"""
NEW_CHECK = """            !std::memcmp(m.words, words, sizeof(words))) {"""
OLD_TAIL = """    for (int i = 0; i < 4; i++) {
        if (stages.view[i]) continue;
        uint8_t kind = stages.info[i].kind;
        stages.view[i] = dummy_[kind == kTex3D ? 1 : kind == kTexCube ? 2 : 0].desc;
        if (stages.info[i].shadow) stages.info[i].shadow = 0;
    }
"""
BIND = """        stages.view[i] = BindTexture(s, i, stages);"""
CHANGES = ((OLD, NEW), (OLD_CHECK, NEW_CHECK), (OLD_TAIL, ""), (BIND, BIND + """
        if (!stages.view[i]) {
            const auto kind = stages.info[i].kind;
            stages.view[i] = dummy_[kind == kTex3D ? 1 : kind == kTexCube ? 2 : 0].desc;
            stages.info[i].shadow = 0;
        }"""))


def deko(text, edit):
    if text.count("    DrawTextures stages;") != 1:
        raise ValueError("Check stage initialization")
    for a, b in CHANGES:
        if text.count(a) != 1:
            raise ValueError("Check texture binding")
        text = edit(text, a, b)
    text = edit(text, "    StageMemo stage_memo_[4];",
                "    StageMemo stage_memo_[4];\n    uint64_t empty_stages_ = 0;")
    text = edit(text, "perf: texture stages remembered", "perf: bound texture stages remembered")
    return edit(text, "    stage_memo_hits_ = stage_memo_misses_ = 0;", """    LOGR("cpu: empty texture stages %.0f/frame", double(empty_stages_) / n);
    empty_stages_ = 0;
    stage_memo_hits_ = stage_memo_misses_ = 0;""")
