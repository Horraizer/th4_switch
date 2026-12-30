#ifndef __SWITCH__
    const bool audit_state_ = std::getenv("THPS_VERIFY_STATE") != nullptr;
    size_t checked_ = 0;
    uint64_t state_calls_ = 0, state_frames_ = 0, header_count_ = 0, header_skips_ = 0;

    void CaptureExpected(const State& s, ExpectedHeaders& expected) {
        for (size_t i = 0; i < s.textures.size(); ++i) Snapshot(s.textures[i], expected.rec[i]);
        for (size_t i = 0; i < s.palettes.size(); ++i) Snapshot(s.palettes[i], expected.rec[4+i]);
        for (size_t i = 0; i < s.streams.size(); ++i) Snapshot(s.streams[i].vb, expected.rec[8+i]);
        Snapshot(s.rt.header, expected.rec[24]);
        Snapshot(s.zs.header, expected.rec[25]);
    }

    void VerifyHeaders(const Batch& b) {
        RequireQuad(checked_ < b.expected.size(), "unexpected command");
        const auto& src = b.expected[checked_++];
        ExpectedHeaders dst;
        CaptureExpected(state_, dst);
        for (size_t i = 0; i < kHeaderCount; ++i) {
            uint32_t guest, actual;
            std::memcpy(&guest, src.rec[i], 4);
            std::memcpy(&actual, dst.rec[i], 4);
            RequireQuad(!!guest == !!actual, "invalid binding");
            if (!guest) continue;
            RequireQuad(actual - ring_ < kHeaderRing, "unresolved guest header");
            RequireQuad(!std::memcmp(src.rec[i]+4, dst.rec[i]+4, kHeaderBytes), "stale header");
            ++header_count_;
        }
        ++state_calls_;
        header_skips_ += src.skipped;
    }

    void ReportHeaders() {
        if (++state_frames_ % 600) return;
        std::fprintf(stderr, "verified headers: states %llu, total %llu, skipped %llu\n",
            (unsigned long long)state_calls_, (unsigned long long)header_count_, (unsigned long long)header_skips_);
        state_calls_ = header_count_ = header_skips_ = 0;
    }
#endif
