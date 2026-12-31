"""Retain validated vertex ranges between batches and deko uploads."""


def runtime(path, text, edit):
    if path == "gpu/vertex.cpp":
        # FvfInputs(0x142) is always XYZ + diffuse + one UV pair.
        start = text.index("bool DrawFvfSpan(")
        end = text.index("bool DrawStreamSpans(", start)
        old = text[start:end]
        new = edit(old, """    const VertexShader* layout = PickLayout(s);
    if (!layout) return false;""", """    uint32_t end = 24;
    if (s.vs_handle != 0x142) {
        const VertexShader* layout = PickLayout(s);
        if (!layout) return false;
        end = layout->stream_stride[0];
    }""")
        new = edit(new, "        const uint32_t end = layout->stream_stride[0];\n", "")
        return edit(text, old, new)
    if path != "gpu/render_thread.cpp":
        return text
    text = edit(text, '#include "gpu/cpu06.h"', '#include "gpu/cpu06.h"\n#include "gpu/geometry08.h"')
    text = edit(text, "struct Batch {", "struct Batch {\n    thps::GeometryBatch geometry;")
    text = edit(text, "        TouchAllState();\n        cur_ = NewBatch();", """        TouchAllState();
        if (thps::static_geometry && !std::getenv("THPS_NO_STATIC")) geometry_.Enable();
        cur_ = NewBatch();""")
    text = edit(text, "        last_present_ = id;", """        last_present_ = id;
        geometry_.Retire(done_.load());""")
    text = edit(text, "            title_window_ = {};", """            LOGR("cpu: static vertices %llu KiB reused, indices %llu KiB reused, %llu KiB stored",
                 (unsigned long long)(geometry_.reused >> 10), (unsigned long long)(geometry_.index_reused >> 10),\n                 (unsigned long long)(geometry_.filled >> 10));
            geometry_.reused = geometry_.index_reused = geometry_.filled = 0;
            title_window_ = {};""")
    text = edit(text, "    std::array<SpanAt, 16> previous_span_{};", """    thps::GeometryStore geometry_;
    std::array<SpanAt, 16> previous_span_{};""")
    text = edit(text, "            if (bounded) PutIndices(c, indices);", """            // d = 1 refers to the ordinary batch. Larger values are
            // immutable index offsets plus two. Leave data at zero.
            uint32_t saved;
            if (bounded && c.c <= 32768 &&
                geometry_.Capture(cur_->geometry, cur_->id, uint32_t(uintptr_t(indices)),
                                  c.c * 2, indices, saved, &c.limits.lo, &c.limits.hi))
                c.d = saved + 2;
            else if (bounded) PutIndices(c, indices);""")
    text = edit(text, "                const RecordedIndices captured", """                if (c.d > 1) data = b.geometry.Resolve(c.d - 2, c.c * 2);
                const RecordedIndices captured""")
    text = edit(text, "            const bool reuse = sp.from == prev.span.from", """            uint32_t saved;
            if (bounded && geometry_.Capture(cur_->geometry, cur_->id, sp.from, sp.bytes, src, saved)) {
                sp.bytes |= thps::kSavedSpan;
                // Stream zero is the entire FVF layout. Write the mask and
                // record in one reservation without changing replay offsets.
                struct Packet { uint32_t mask; SpanAt span; };
                static_assert(sizeof(Packet) == 4 + sizeof(SpanAt) && sizeof(SpanAt) % 4 == 0);
                const Packet packet{1, {sp, saved}};
                c.size = Put(&packet, sizeof(packet)) + 1;
                ++perf_copied_;
                return true;
            }
            const bool reuse = sp.from == prev.span.from""")
    text = edit(text, "            // Only offsets survive vector growth.", """            if (bounded && geometry_.Capture(cur_->geometry, cur_->id, sp.from, sp.bytes, src, at[i])) {
                total -= sp.bytes;
                spans[size_t(i)].bytes |= thps::kSavedSpan;
                continue;
            }
            // Only offsets survive vector growth.""")
    text = edit(text, "            for (const Cmd& c : b->cmds) Execute(*b, c);", """            thps::replay_geometry = b->geometry.view;
            for (const Cmd& c : b->cmds) Execute(*b, c);
            thps::replay_geometry = {};
            b->geometry.Clear();""")
    text = edit(text, "                        copies[size_t(std::countr_zero(m))] = {e.span, b.bytes.data() + e.at};", """                        const uint8_t* ptr;
                        if (e.span.bytes & thps::kSavedSpan) {
                            e.span.bytes &= ~thps::kSavedSpan;
                            ptr = b.geometry.Resolve(e.at, e.span.bytes);
                        } else {
                            ptr = b.bytes.data() + e.at;
                        }
                        copies[size_t(std::countr_zero(m))] = {e.span, ptr};""")
    return text


def switch(path, text, edit):
    if path == "dk_core.h":
        text = edit(text, "#include <deko3d.h>", '#include <deko3d.h>\n#include "gpu/geometry08.h"')
        text = edit(text, "    struct Slot {", "    struct Slot {\n        thps::GeometryMirror vertices;")
        text = edit(text, "    uint32_t UploadFree() const;", """    uint32_t UploadFree() const;
    DkGpuAddr StaticVertex(const void* src, uint32_t bytes, uint32_t draw_budget);""")
    if path == "dk_core.cpp":
        text = edit(text, "    s.upload_used = s.upload_flushed = 0;", """    s.vertices.Begin(config_.upload_mb << 20, s.upload_used);
    s.upload_used = s.upload_flushed = 0;""")
        text = edit(text, "    if (!config_.upload_cached || s.upload_used <= s.upload_flushed) return;", """    auto& v = s.vertices;
    if (v.flushed < v.valid) {
        const uint32_t tail = (slot_ + 1) * (config_.upload_mb << 20) - thps::kGeometryBytes;
        dkMemBlockFlushCpuCache(upload_, tail + v.flushed, v.valid - v.flushed);
        v.flushed = v.valid;
    }
    if (!config_.upload_cached || s.upload_used <= s.upload_flushed) return;""")
        text = edit(text, "    if (!open_ || uint64_t(offset) + bytes > slice) {",
                    "    if (!open_ || uint64_t(offset) + bytes > s.vertices.Limit(slice)) {")
        text = edit(text, "uint32_t Core::UploadFree() const {", """DkGpuAddr Core::StaticVertex(const void* src, uint32_t bytes, uint32_t draw_budget) {
    if (!open_ || !config_.upload_cached) return 0;
    Slot& s = slots_[slot_];
    const uint32_t slice = config_.upload_mb << 20, base = slot_ * slice;
    uint32_t offset;
    if (!s.vertices.Bind(thps::replay_geometry, src, bytes, upload_cpu_ + base, slice,
                         s.upload_used, draw_budget, offset)) return 0;
    return upload_gpu_ + base + offset;
}

uint32_t Core::UploadFree() const {""")
        text = edit(text, "    return used < slice ? slice - used : 0;", """    const uint32_t limit = slots_[slot_].vertices.Limit(slice);
    return used < limit ? limit - used : 0;""")
    if path == "deko.cpp":
        text = edit(text, "        Upload v = Reserve(std::max<uint32_t>(b.bytes, 4), 16);", """        if (thps::replay_geometry.data) {
            if (DkGpuAddr addr = core_.StaticVertex(b.src, b.bytes, need)) {
                vbuf[i] = addr;
                static_bytes_ += b.bytes;
                continue;
            }
        }
        Upload v = Reserve(std::max<uint32_t>(b.bytes, 4), 16);""")
        text = edit(text, """        ib = Reserve(ibytes, 4);
        if (!ib) return;
        std::memcpy(ib.cpu, a.index_src, ibytes);
        upload_bytes_ += ibytes;""", """        if (a.index16 && thps::replay_geometry.data)
            ib.gpu = core_.StaticVertex(a.index_src, ibytes, need);
        if (ib.gpu) {
            static_bytes_ += ibytes;
        } else {
            ib = Reserve(ibytes, 4);
            if (!ib) return;
            std::memcpy(ib.cpu, a.index_src, ibytes);
            upload_bytes_ += ibytes;
        }""")
        text = edit(text, "    uint64_t work_ = 0;", "    uint64_t static_bytes_ = 0;\n    uint64_t work_ = 0;")
        text = edit(text, "    upload_bytes_ = 0;", """    LOGR("perf: static vertex bindings incl indices %.0f KiB/frame", static_bytes_ / (1024.0 * n));
    static_bytes_ = 0;
    upload_bytes_ = 0;""")
    return text


def settings(text, edit):
    text = edit(text, '#include "gpu/backend.h"', '#include "gpu/backend.h"\n#include "gpu/geometry08.h"')
    text = edit(text, '                  {"draw_copy", gpu::g_draw_copy.load()},',
                '                  {"static_geometry", thps::static_geometry},\n                  {"draw_copy", gpu::g_draw_copy.load()},')
    return edit(text, '    gpu::g_draw_copy = t["draw_copy"]',
                '    thps::static_geometry = t["static_geometry"].value_or(true);\n    gpu::g_draw_copy = t["draw_copy"]')
