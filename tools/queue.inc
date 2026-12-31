    // Only the command still at the end of the producer's private batch may
    // grow. Compare the same fields as SendState, plus resource contents:
    // a title can repoint a texture through an unchanged header address.
    struct QuadResources {
        uint8_t rec[10][4 + kHeaderBytes];
        uint64_t epoch;
        bool feedback;
    };
    QuadResources last_quad_{};
    uint32_t quad_frames_ = 0, quad_lists_ = 0, quad_merges_ = 0;
    uint64_t quad_bytes_ = 0;

    void CaptureQuadResources(const State& s, QuadResources& res) {
        res.epoch = DirtyEpochNow();
        res.feedback = false;
        for (size_t i = 0; i < 4; i++) {
            Snapshot(s.textures[i], res.rec[i]);
            Snapshot(s.palettes[i], res.rec[i+4]);
            if (s.textures[i]) {
                uint32_t addr;
                std::memcpy(&addr, res.rec[i] + 8, 4);
                addr = mem::VirtualFromPhysical(addr);
                if ((s.rt.header && addr == mem::VirtualFromPhysical(s.rt.data)) ||
                    (s.zs.header && addr == mem::VirtualFromPhysical(s.zs.data)))
                    res.feedback = true;
            }
        }
        Snapshot(s.rt.header, res.rec[8]);
        Snapshot(s.zs.header, res.rec[9]);
    }

    bool MatchesQuad(const State& s, const QuadResources& res) const {
        if (res.feedback || last_quad_.feedback || res.epoch != last_quad_.epoch ||
            std::memcmp(res.rec, last_quad_.rec, sizeof(res.rec)) ||
            s.vs != sent_.vs || s.ps != sent_.ps ||
            std::memcmp(&s.streams, &sent_.streams, sizeof(s.streams)) ||
            std::memcmp(&s.rt, &sent_.rt, sizeof(s.rt)) ||
            std::memcmp(&s.zs, &sent_.zs, sizeof(s.zs))) return false;
        const auto* a = reinterpret_cast<const uint8_t*>(&s);
        const auto* b = reinterpret_cast<const uint8_t*>(&sent_);
        for (const Range& r : ranges_)
            if (!Same(a + r.off, b + r.off, r.len)) return false;
        return true;
    }

    bool DrawLists(const State& s, uint32_t prim, uint32_t count, const void* src) override {
        static const bool diag = [] {
            const char* copy = std::getenv("FNR3_DRAW_COPY");
            return std::getenv("FNR3_SYNC_DRAWS") || (copy && !std::strcmp(copy, "0"));
        }();
        if (diag || g_track_state || !ring_ || !g_draw_copy.load(std::memory_order_relaxed) ||
            !g_native_polygons.load(std::memory_order_relaxed) || s.simple[kMCountEnable >> 2]) return false;
        const Stamp t = StampNow();
        const uint32_t bytes = count * s.streams[0].stride;
        QuadResources res;
        CaptureQuadResources(s, res);
        Cmd* tail = cur_->cmds.empty() ? nullptr : &cur_->cmds.back();
        if (tail && tail->op == Op::Lists && tail->a == prim && tail->c + count <= 4096 &&
            tail->data + tail->size == cur_->bytes.size() && MatchesQuad(s, res)) {
            Put(src, bytes);
            tail->size += bytes;
            tail->c += count;
            ++quad_merges_;
        } else {
            SendState(s);
            Cmd c{Op::Lists};
            c.a = prim;
            c.data = Put(src, bytes);
            c.size = bytes;
            c.c = count;
            cur_->cmds.push_back(c);
            last_quad_ = res;
            TrackDraw(s);
        }
        ++quad_lists_;
        quad_bytes_ += bytes;
        ++perf_draws_;
        ++perf_copied_;
        perf_copied_bytes_ += bytes;
        perf_capture_ns_ += StampNs(t);
        return true;
    }
