"""Low-rate CPU timings. Keep full draw timestamps opt-in."""


def runtime(sub, text, edit):
    if sub != "gpu/render_thread.cpp":
        return text
    text = edit(text, '#include "gpu/backend.h"', '#include "gpu/backend.h"\n#include "gpu/cpu06.h"')
    text = edit(text, "    void FlushPerf() {", """    thps::TitleWindow title_window_;
    thps::DrawSampler title_sampler_;
    Stamp title_start_{};
    bool have_start_ = false;
    void FlushPerf() {""")
    text = edit(text, """        SendState(s);
        Cmd c{Op::Draw};""", """        SendState(s);
        const bool sample = title_sampler_.Next();
        const uint64_t state_ns = sample ? StampNs(t) : 0;
        Cmd c{Op::Draw};""")
    text = edit(text, "        bool copied = copy && CopyVertices(s, c);",
                """        bool copied = copy && CopyVertices(s, c);
        if (sample) title_window_.Sample(state_ns, StampNs(t));""")
    return edit(text, """        FlushPerf();
        // the title records one frame while the one before it draws
        Wait(last_present_, WaitFor::Frame, nullptr);
        last_present_ = id;""", """        if (have_start_) title_window_.Frame(StampNs(title_start_), perf_draws_, perf_capture_ns_);
        FlushPerf();
        Wait(last_present_, WaitFor::Frame, nullptr);
        last_present_ = id;
        if (!quad_frames_) {
            const auto count = title_sampler_.Take();
            const double divisor = double(count ? count : 1);
            const auto& w = title_window_;
            LOGR("cpu: title between frame waits: %u frames, mean %.2f ms, peak %.2f ms, %u over budget; "
                 "draw samples %llu, state %.0f ns, indices+vertices %.0f ns",
                 w.frames, double(w.total) / 1e6 / (w.frames ? w.frames : 1), double(w.peak) / 1e6,
                 w.late, (unsigned long long)count, w.state / divisor, w.geometry / divisor);
            const double frames = w.frames ? w.frames : 1;
            const double late = w.late ? w.late : 1;
            LOGR("cpu: title mean %.0f draws, %.2f ms draw capture. Over budget %u frames: "
                 "%.0f draws, %.2f ms draw capture, %.2f ms total per late frame",
                 w.draws / frames, w.capture / frames / 1e6, w.late,
                 w.late_draws / late, w.late_capture / late / 1e6, w.late_total / late / 1e6);
            title_window_ = {};
        }
        have_start_ = true;
        title_start_ = StampNow();""")


def deko(text, edit):
    text = edit(text, '#include "host.h"', '#include "gpu/cpu06.h"\n#include "host.h"')
    text = edit(text, "    uint64_t phase_ns_[kPhases] = {};",
                "    thps::DrawSampler render_sampler_;\n    uint64_t phase_ns_[kPhases] = {};")
    text = edit(text, "    const bool profile = gpu::g_gpu_draw_times;",
                "    const bool profile = render_sampler_.Next(gpu::g_gpu_draw_times);")
    text = edit(text, "perf: phase timing off,", "perf: sampled CPU phases,")
    return edit(text, "    pipeline_hits_ = 0;", """    const auto samples = render_sampler_.Take();
    const double to_ns = n * 1e6 / double(samples ? samples : 1);
    LOGR("cpu: screen acquire %.2f, slot reset %.2f, present %.2f ms/frame; "
         "%llu draw samples (ns/draw): assemble %.0f, targets %.0f, shaders %.0f, textures %.0f, "
         "constants %.0f, upload %.0f, bind %.0f, samplers %.0f, record %.0f",
         ph[kPhAcquire], ph[kPhReset], ph[kPhPresent], (unsigned long long)samples,
         ph[kPhAssemble]*to_ns, ph[kPhTargets]*to_ns, ph[kPhShaders]*to_ns, ph[kPhTextures]*to_ns,
         ph[kPhConstants]*to_ns, ph[kPhUpload]*to_ns, ph[kPhPipeline]*to_ns,
         ph[kPhSets]*to_ns, ph[kPhRecord]*to_ns);
    pipeline_hits_ = 0;""")
