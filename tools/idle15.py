"""Reuse an already synchronous GPU idle point only on its empty successor."""

BEFORE = """    void Flush() override {
        cur_->cmds.push_back(Cmd{Op::Flush});
        Wait(Submit(), WaitFor::Flush, "flush");
    }"""
AFTER = """    // Title thread under the device lock. A revert can destroy many
    // temporary meshes, each requesting a GPU idle point. The first Flush
    // blocks until every earlier command and the GPU itself have finished.
    // No work can have reached the renderer since then if its successor
    // batch is still current and empty. Never hide a guest fence.
    uint64_t idle_batch_ = 0;
    unsigned idle_waits_ = 0, idle_repeats_ = 0;
#ifndef __SWITCH__
    unsigned audit_frame_ = 0, audit_waits_ = 0, audit_repeats_ = 0;
#endif
    void Flush() override {
        if (cur_->id == idle_batch_ && cur_->cmds.empty()) {
            ++idle_repeats_;
            return;
        }
        cur_->cmds.push_back(Cmd{Op::Flush});
        const uint64_t submitted = Submit();
        Wait(submitted, WaitFor::Flush, "flush");
        idle_batch_ = submitted + 1;
        ++idle_waits_;
    }"""


def runtime(path, text, edit):
    if path != "gpu/render_thread.cpp":
        return text
    text = edit(text, BEFORE, AFTER)
    text = edit(text, "uint32_t Fence() override { return uint32_t(cur_->id); }",
                "uint32_t Fence() override { idle_batch_ = 0; return uint32_t(cur_->id); }")
    text = edit(text, "        if (++quad_frames_ == 600) {", '''#ifndef __SWITCH__
        static const bool audit_idle = std::getenv("THPS_VERIFY_REVERT") != nullptr;
        if (audit_idle) {
            if (idle_waits_ != audit_waits_ || idle_repeats_ != audit_repeats_)
                LOGR("verified idle frame %u: %u waits %u empty", audit_frame_,
                     idle_waits_ - audit_waits_, idle_repeats_ - audit_repeats_);
            ++audit_frame_;
            audit_waits_ = quad_frames_ == 599 ? 0 : idle_waits_;
            audit_repeats_ = quad_frames_ == 599 ? 0 : idle_repeats_;
        }
#endif
        if (++quad_frames_ == 600) {''')
    return edit(text, "            title_window_ = {};", """            LOGR("cpu: GPU idle waits %u, empty repeats %u", idle_waits_, idle_repeats_);
            idle_waits_ = idle_repeats_ = 0;
            title_window_ = {};""")
