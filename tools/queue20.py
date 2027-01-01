"""Keep two complete render-thread header snapshots in one cache line."""
OLD_COPY = """    struct HeaderCopy {
        uint32_t at = 0;
        uint64_t made = 0;  // ring_pos_ after it was written
        uint8_t bytes[kHeaderBytes];
    };
    std::unordered_map<uint32_t, HeaderCopy> headers_;  // the copies of headers pushed out of recent_headers_"""
NEW_COPY = """    struct HeaderCopy {
        uint64_t made = 0;
        uint32_t key = 0;
        uint8_t bytes[kHeaderBytes]{};
    };
    static_assert(sizeof(HeaderCopy) == 32 && kHeaderSlot == 32 && kHeaderBytes == 20);
    std::unordered_map<uint32_t, HeaderCopy> headers_;  // overflow while both ways are live"""
OLD_SLOTS = """    struct HeaderSlot {
        uint32_t key = 0;
        HeaderCopy copy;
    };
    std::array<HeaderSlot, 4096> recent_headers_{};"""
NEW_SLOTS = """    struct alignas(64) HeaderPair { HeaderCopy first, second; };
    static_assert(sizeof(HeaderPair) == 64);
    std::array<HeaderPair, 4096> recent_headers_{};

    [[gnu::noinline]] HeaderCopy& HeaderMiss(HeaderPair& pair, uint32_t key) {
        // Neither resident can be displaced while its address is live.
        // Overflow uses the map directly instead of swapping two map entries.
        auto live = [&](const HeaderCopy& c) {
            return c.made && ring_pos_ - c.made < kHeaderRing / 2;
        };
        const bool first = live(pair.first);
        if (first && live(pair.second)) return headers_[key];
        auto& slot = first ? pair.second : pair.first;
        auto it = headers_.find(key);
        if (it == headers_.end()) slot = HeaderCopy{};
        else {
            slot = it->second;
            headers_.erase(it);
        }
        slot.key = key;
        return slot;
    }"""
OLD = """        HeaderSlot& r = recent_headers_[RecentSlot(header)];
        if (r.key != header) {
            // the slot's header goes to the map with its copy, which it finds there again (same address) when it is back
            if (r.key) headers_[r.key] = r.copy;
            auto it = headers_.find(header);
            r.copy = it != headers_.end() ? it->second : HeaderCopy{};
            r.key = header;
        }
        HeaderCopy& c = r.copy;
        if (c.made && !std::memcmp(c.bytes, now, kHeaderBytes) && ring_pos_ - c.made < kHeaderRing / 2) return c.at;
        c.at = Scratch(now, kHeaderBytes);
        c.made = ring_pos_;
        std::memcpy(c.bytes, now, kHeaderBytes);
        return c.at;"""
NEW = """        auto& pair = recent_headers_[RecentSlot(header)];
        auto& c = pair.first.key == header ? pair.first :
                  pair.second.key == header ? pair.second : HeaderMiss(pair, header);
        // Scratch advances by exactly one slot after any wrap padding.
        // Recover the original address only for an identical live snapshot.
        if (c.made && ring_pos_ - c.made < kHeaderRing / 2 &&
            !std::memcmp(c.bytes, now, kHeaderBytes))
            return ring_ + uint32_t((c.made - kHeaderSlot) % kHeaderRing);
        const uint32_t at = Scratch(now, kHeaderBytes);
        c.made = ring_pos_;
        std::memcpy(c.bytes, now, kHeaderBytes);
        return at;"""
CHANGES = ((OLD_COPY, NEW_COPY), (OLD_SLOTS, NEW_SLOTS), (OLD, NEW))


def runtime(path, text, edit):
    if path != "gpu/render_thread.cpp":
        return text
    if all(text.count(b) == 1 and a not in text for a, b in CHANGES):
        return text
    for a, b in CHANGES:
        if text.count(a) != 1 or b in text:
            raise ValueError("Recheck render header cache")
        text = edit(text, a, b)
    return text
