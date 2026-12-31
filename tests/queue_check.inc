#ifndef __SWITCH__
    // Silent PC diagnostic only. Record each original list before the queue
    // takes ownership. Verify its full bytes and effective state after GPU
    // input assembly, including the headers rebound by the render thread.
    struct InputQuad {
        uint32_t prim, count, stride;
        const void* vs;
        const void* ps;
        Surface rt, zs;
        QuadResources resources;
        std::vector<uint8_t> vertices, state;
    };
    const bool audit_enabled_ = std::getenv("THPS_VERIFY_QUADS") != nullptr;
    std::mutex audit_lock_;
    std::deque<InputQuad> audit_pending_;
    uint32_t audit_frames_ = 0, audit_lists_ = 0, audit_calls_ = 0;
    uint64_t audit_bytes_ = 0;
    static void RequireQuad(bool good, const char* what) {
        if (!good) {
            std::fprintf(stderr, "FAIL quad consistency: %s\n", what);
            std::fflush(stderr);
            std::abort();
        }
    }
    void RememberQuad(const State& s, uint32_t prim, uint32_t count, const void* src, const QuadResources& res) {
        if (!audit_enabled_) return;
        InputQuad item{prim, count, s.streams[0].stride, s.vs.get(), s.ps.get(), s.rt, s.zs, res, {}, {}};
        const auto* a = static_cast<const uint8_t*>(src);
        item.vertices.assign(a, a + count * item.stride);
        const auto* b = reinterpret_cast<const uint8_t*>(&s);
        for (auto r : ranges_) item.state.insert(item.state.end(), b + r.off, b + r.off + r.len);
        std::lock_guard lock(audit_lock_);
        audit_pending_.push_back(std::move(item));
    }
    void CheckQuad(uint32_t prim, uint32_t count) {
        if (!audit_enabled_) return;
        Assembled a;
        RequireQuad(Assemble(state_, prim, 0, count, nullptr, a) &&
                    (prim == 8 ? a.native_prim == 8 : prim == 5 && a.native_prim == 0 &&
                     a.topology == Topology::Triangles && !a.strip) &&
                    a.buffer_count == 1 && a.draw_count == count && a.vertex_count == count, "layout");
        const auto& vb = a.buffers[0];
        RequireQuad(vb.bytes == count * vb.stride, "size");
        QuadResources actual;
        CaptureQuadResources(state_, actual);
        uint32_t pos = 0;
        while (pos < count) {
            InputQuad item;
            {
                std::lock_guard lock(audit_lock_);
                RequireQuad(!audit_pending_.empty(), "extra list");
                item = std::move(audit_pending_.front());
                audit_pending_.pop_front();
            }
            RequireQuad(item.prim == prim && item.stride == vb.stride && pos + item.count <= count, "range");
            RequireQuad(!std::memcmp(item.vertices.data(), vb.src + pos * vb.stride, item.vertices.size()), "bytes");
            RequireQuad(item.vs == state_.vs.get() && item.ps == state_.ps.get(), "shaders");
            const auto* b = reinterpret_cast<const uint8_t*>(&state_);
            size_t off = 0;
            for (auto r : ranges_) {
                RequireQuad(!std::memcmp(item.state.data() + off, b + r.off, r.len), "state");
                off += r.len;
            }
            for (size_t i = 0; i < 10; ++i)
                RequireQuad(!std::memcmp(actual.rec[i]+4, item.resources.rec[i]+4, kHeaderBytes), "resource");
            auto same = [](const Surface& l, const Surface& r) {
                return l.data == r.data && l.format == r.format && l.size == r.size && !!l.header == !!r.header;
            };
            RequireQuad(same(item.rt, state_.rt) && same(item.zs, state_.zs), "target");
            pos += item.count;
            ++audit_lists_;
        }
        ++audit_calls_;
        audit_bytes_ += vb.bytes;
    }
    void ReportQuads() {
        if (!audit_enabled_ || ++audit_frames_ < 600) return;
        LOGR("THPS4: verified batches: lists %u, calls %u, bytes %llu", audit_lists_, audit_calls_,
             (unsigned long long)audit_bytes_);
        audit_frames_ = audit_lists_ = audit_calls_ = 0;
        audit_bytes_ = 0;
    }
#endif
