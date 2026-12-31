"""Small, checked transformations over the local 4928 runtime and Switch backend."""
from pathlib import Path


def section(text, start, end, replacement):
    a = text.index(start)
    b = text.index(end, a + len(start))
    return text[:a] + replacement + text[b:]


def runtime(name, text, edit):
    if name == "xdk/d3d8.cpp":
        text = edit(text, "    for (uint32_t i = gpu::kRsDeferredFirst; i < gpu::kRsComplexFirst; i++) g_state.rs[i] = R32(kRenderState + i * 4);",
                    """    // Only the contiguous deferred words. Complex slots have their own setters.
    constexpr uint32_t first = gpu::kRsDeferredFirst;
    std::memcpy(&g_state.rs[first], HostPtr(kRenderState + first * 4), (gpu::kRsComplexFirst - first) * 4);
    if constexpr (logx::kVerbose) {""")
        text = section(text, "    for (int s = 0; s < 4; s++)\n        for (uint32_t i = 0; i < gpu::kTssBumpEnvMat00;", "\n}",
                       """    }
    for (uint32_t stage = 0; stage < 4; ++stage)
        std::memcpy(g_state.tss[stage].data(), HostPtr(kTextureState + stage * kStageStates * 4), gpu::kTssBumpEnvMat00 * 4);""")
    if name == "kernel/files.cpp":
        text = files(text, edit)
    if name == "xdk/xapi.cpp":
        text = xapi(text, edit)
    if name == "gpu/render_thread.cpp":
        text = queue(text, edit)
    return text


def queue(text, edit):
    text = edit(text, "struct Batch {", """constexpr size_t kHeaderCount = 4 + 4 + 16 + 2;
static_assert(kGroupRefresh * kHeaderCount * kHeaderSlot < kHeaderRing / 2);
#ifndef __SWITCH__
struct ExpectedHeaders {
    uint8_t rec[kHeaderCount][4 + kHeaderBytes];
    uint32_t skipped = 0;
};
#endif
struct Batch {
#ifndef __SWITCH__
    std::vector<ExpectedHeaders> expected;
#endif""")
    text = edit(text, "            b->cmds.clear();", """            b->cmds.clear();
#ifndef __SWITCH__
            if (audit_state_) {
                RequireQuad(checked_ == b->expected.size(), "missing command");
                b->expected.clear();
                checked_ = 0;
            }
#endif""")
    text = edit(text, "    void HeaderAt(const void* field, uint32_t header) {",
                """    bool compact_streams_ = false;
    uint8_t last_headers_[kHeaderCount][4 + kHeaderBytes]{};
    void HeaderAt(const void* field, uint32_t header, size_t slot, bool reuse) {""")
    text = edit(text, "        Snapshot(header, rec);\n        uint32_t head[2]", """        Snapshot(header, rec);
        if (reuse && !std::memcmp(rec, last_headers_[slot], sizeof(rec))) {
#ifndef __SWITCH__
            if (audit_state_) ++cur_->expected.back().skipped;
#endif
            return;
        }
        std::memcpy(last_headers_[slot], rec, sizeof(rec));
        uint32_t head[2]""")
    text = edit(text, "    void SendState(const State& s) {", Path("tests/headers.inc").read_text("ascii") +
                """    void SendState(const State& s) {
#ifndef __SWITCH__
        if (audit_state_) CaptureExpected(s, cur_->expected.emplace_back());
#endif""")
    text = edit(text, """            for (const Range& r : ranges_)
                for (size_t off = r.off, end = r.off + r.len; off < end; off += 64)
                    Delta(sent + off, now + off, std::min<size_t>(64, end - off));""",
                """            // Compare stable spans in larger runs. Changes still use the exact 64-byte wire format.
            for (const Range& r : ranges_) {
                for (size_t off = r.off, end = r.off + r.len; off < end; off += 512) {
                    const size_t stop = std::min(off + 512, end);
                    if (stop - off >= 256 && Same(sent + off, now + off, stop - off)) continue;
                    for (size_t p = off; p < stop; p += 64)
                        Delta(sent + p, now + p, std::min<size_t>(64, stop - p));
                }
            }""")
    text = section(text, "        if (read_textures) {", "        if (s.vs.get()", """
        // A pointer delta restores guest addresses for its entire group. Resolve
        // every live member then. Otherwise identical adjacent snapshots may
        // retain their ring addresses. Copy can allocate arbitrary scratch, so
        // renew after any other command and before half a ring could elapse.
        const Op prev = cur_->cmds.empty() ? Op::Flush : cur_->cmds.back().op;
        const bool reuse = !track && sends_ % kGroupRefresh &&
            (prev == Op::Draw || prev == Op::Lists || prev == Op::Clear);
        if (read_textures) {
            const size_t before = cur_->bytes.size();
            Delta(&sent_.textures, &s.textures, sizeof(s.textures));
            const bool keep = reuse && before == cur_->bytes.size();
            for (size_t i = 0; i < 4; i++) HeaderAt(&sent_.textures[i], s.textures[i], i, keep);
        }
        if (read_palettes) {
            const size_t before = cur_->bytes.size();
            Delta(&sent_.palettes, &s.palettes, sizeof(s.palettes));
            const bool keep = reuse && before == cur_->bytes.size();
            for (size_t i = 0; i < 4; i++) HeaderAt(&sent_.palettes[i], s.palettes[i], 4+i, keep);
        }
        if (read_streams) {
            // Most world draws replace just stream 0. Header records already
            // write the resolved buffer pointer. Send only a changed stride
            // beside them and keep the full group on both mode transitions.
            static constexpr State::Stream empty[15]{};
            static_assert(sizeof(s.streams) == sizeof(empty) + sizeof(State::Stream));
            const bool one = !track && ring_ &&
                !std::memcmp(s.streams.data() + 1, empty, sizeof(empty));
            if (one && compact_streams_) {
                auto& dst = sent_.streams[0];
                const auto& src = s.streams[0];
                if (src.vb) {
                    const bool keep = reuse && dst.vb == src.vb;
                    dst.vb = src.vb;
                    Delta(&dst.stride, &src.stride, sizeof(src.stride));
                    HeaderAt(&dst.vb, src.vb, 8, keep);
                } else {
                    Delta(&dst, &src, sizeof(src));
                }
            } else {
                const size_t before = cur_->bytes.size();
                Delta(&sent_.streams, &s.streams, sizeof(s.streams));
                const bool keep = reuse && before == cur_->bytes.size();
                for (size_t i = 0; i < s.streams.size(); i++) HeaderAt(&sent_.streams[i].vb, s.streams[i].vb, 8+i, keep);
            }
            compact_streams_ = one;
        }
        if (read_targets) {
            const size_t before = cur_->bytes.size();
            Delta(&sent_.rt, &s.rt, sizeof(s.rt));
            Delta(&sent_.zs, &s.zs, sizeof(s.zs));
            const bool keep = reuse && before == cur_->bytes.size();
            HeaderAt(&sent_.rt.header, s.rt.header, 24, keep);
            HeaderAt(&sent_.zs.header, s.zs.header, 25, keep);
        }
""")
    text = edit(text, "    void Execute(const Batch& b, const Cmd& c) {", """    void Execute(const Batch& b, const Cmd& c) {
#ifndef __SWITCH__
        if (audit_state_ && (c.op == Op::Draw || c.op == Op::Clear || c.op == Op::Lists)) VerifyHeaders(b);
#endif""")
    text = edit(text, "                ReportQuads();", """                ReportQuads();
                if (audit_state_) ReportHeaders();""")
    return text


def gfx_common(text, edit):
    text = edit(text, "LockSig(Texture& t, const TextureDesc& d, uint32_t total)",
                "LockSig(Texture& t, const TextureDesc& d, uint32_t total, uint64_t epoch)")
    return edit(text, "    const uint64_t epoch = DirtyEpoch(d.data);\n", "")


def deko(text, edit):
    text = edit(text, '#include "host.h"', '#include "host.h"\n#include "render_cache.h"')
    text = edit(text, "struct Tex {", "struct Tex {\n    thps::GuestWrites writes;")
    text = section(text, "    if (t.frame != presents_ + 1", "    if (fi.depth) info.shadow", """    uint32_t total = 0;
    auto size = [&] { if (!total) total = TotalSize(d); return total; };
    if (thps::NeedsUpload(t, same, presents_, palette.hash, DirtyEpochNow(), check_frames_, key,
            [&] { return DirtyEpoch(d.data); },
            [&] {
                sig_bytes_ += std::min<uint32_t>(size(), 1024);
                return MemSigSampled(d.data, total);
            },
            [&](uint64_t epoch) {
                sig_bytes_ += size() <= 65536 ? total : 4096;
                return MemSig(d.data, total) ^ LockSig(t, d, total, epoch);
            })) {
        tex_uploads_++;
        tex_upload_bytes_ += total;
        UploadTexture(t, d, fi, static_cast<const uint8_t*>(kernel::HostPtr(d.data)), palette.va ? palette.colours : nullptr);
    }
""")
    text = edit(text, "    if (src) Sample(*src);\n    Barrier();",
                "    if (src) Sample(*src);\n    if (src && gamma_) Sample(lut_);\n    Barrier();")
    text = edit(text, "    uint64_t t = TickNs(), t2;\n    auto phase = [&](Phase p) {",
                """    const bool profile = gpu::g_gpu_draw_times;
    uint64_t t = profile ? TickNs() : 0, t2;
    auto phase = [&](Phase p) {
        if (!profile) return;""")
    text = edit(text, '    LOGR("perf: rt ms a frame:', '    if (gpu::g_gpu_draw_times) LOGR("perf: rt ms a frame:')
    text = edit(text, "    compiles_ = compile_ns_ = 0;", """    else LOGR("perf: phase timing off, constants reused %.0f%%, %llu shaders compiled, pipeline reuses %llu",
              reused, (unsigned long long)compiles_, (unsigned long long)pipeline_hits_);
    pipeline_hits_ = 0;
    compiles_ = compile_ns_ = 0;""")
    text = edit(text, "    Image lut_;", """    Image lut_;
    thps::DrawBindings<Assembled> bindings_;
    uint64_t pipeline_hits_ = 0;
    const DkShader* blit_[2] = {};""")
    text = edit(text, "    Precompile();\n    SmaaShaders();", """    Precompile();
    uint64_t hash;
    blit_[0] = Module(kBlitHlsl, "vs", vkshader::Stage::Vertex, hash);
    blit_[1] = Module(kBlitHlsl, "psmain", vkshader::Stage::Pixel, hash);
    if (!blit_[0] || !blit_[1]) return false;
    SmaaShaders();""")
    text = edit(text, """    uint64_t hv, hp;
    const DkShader* vs = Module(kBlitHlsl, "vs", vkshader::Stage::Vertex, hv);
    const DkShader* ps = Module(kBlitHlsl, "psmain", vkshader::Stage::Pixel, hp);""",
                """    const DkShader* vs = blit_[0];
    const DkShader* ps = blit_[1];""")
    text = section(text, "// SMAA's six shaders", "    static const char* const kEntries[6]", """// The port reads post settings once, before Init. Load just the selected modules.
void DekoBackend::SmaaShaders() {
    const int aa = host::Antialiasing();
    const bool sharp = host::Sharpness() > 0;
    if (aa == 1 || sharp) {
        uint64_t hash;
        const auto* vs = Module(kPostHlsl, "post_vs", vkshader::Stage::Vertex, hash);
        if (aa == 1) {
            smaa_shaders_[6] = vs;
            smaa_shaders_[7] = Module(kPostHlsl, "fxaa_ps", vkshader::Stage::Pixel, hash);
            if (!vs || !smaa_shaders_[7]) LOGE("deko3d: FXAA does not compile: FXAA off");
        }
        if (sharp) {
            rcas_[0] = vs;
            rcas_[1] = Module(kPostHlsl, "rcas_ps", vkshader::Stage::Pixel, hash);
            if (!vs || !rcas_[1]) LOGE("deko3d: RCAS does not compile: no sharpness");
        }
    }
    if (aa != 2) return;
""")
    text = section(text, "    uint64_t hash;\n    const DkShader* post = Module(kPostHlsl", "    for (int i = 0; i < 6; i++) {", "")
    text = edit(text, "SMAA, FXAA and RCAS shaders ready", "SMAA shaders ready")
    text = edit(text, "    core_.BeginWork(work_);", "    bindings_.Reset();\n    core_.BeginWork(work_);")
    text = edit(text, "    DkImageView cv, dv;\n    if (color)", "    bindings_.Reset();\n    DkImageView cv, dv;\n    if (color)")
    text = edit(text, "    Target* rt = (flags & kClearTarget)", "    bindings_.Reset();\n    Target* rt = (flags & kClearTarget)")
    text = edit(text, "    dkCmdBufBindShaders(cmd,", "    bindings_.Reset();\n    dkCmdBufBindShaders(cmd,")
    text = edit(text, """    const DkShader* pair[] = {sh.vs, sh.ps};
    bindings_.Reset();
    dkCmdBufBindShaders(cmd, DkStageFlag_GraphicsMask, pair, 2);""",
                """    const bool reuse = bindings_.Reuse(pgen, sh.vs, sh.ps, a);
    if (!reuse) {
        const DkShader* pair[] = {sh.vs, sh.ps};
        dkCmdBufBindShaders(cmd, DkStageFlag_GraphicsMask, pair, 2);
    }""")
    text = edit(text, "    BindState(s, a, sh);", "    if (!reuse) BindState(s, a, sh);\n    else ++pipeline_hits_;")
    return text


def files(text, edit):
    alias = "using FileBytes = std::shared_ptr<const std::vector<uint8_t>>;"
    text = edit(text, alias, "")
    text = edit(text, "struct File : Object {", alias + """
struct File : Object {
    bool small_checked = false;  // under io, including misses on large WADs
    FileBytes small;""")
    text = section(text, "    static std::mutex lock;\n    static std::unordered_map<std::string, FileBytes>", "    std::error_code ec;", """    struct Entry {
        std::once_flag once;
        FileBytes bytes;
    };
    static std::mutex lock;
    static std::unordered_map<std::string, Entry> cache;
    static uint64_t used = 0;
    const auto key = f.entry ? "disc:" + std::to_string(reinterpret_cast<uintptr_t>(f.entry)) : f.host.string();
    // Entries are never erased. Concurrent reads of other files need not
    // wait while this one is on the SD card.
    Entry* slot;
    {
        std::lock_guard guard(lock);
        slot = &cache[key];
    }
    std::call_once(slot->once, [&] {
""")
    text = section(text, "    if (ec || !size || size > kSmallFile", "    auto bytes = std::make_shared", """    if (ec || !size || size > kSmallFile) return;
    {
        std::lock_guard guard(lock);
        if (used + size > kSmallFilesBudget) return;
        used += size;
    }
""")
    text = section(text, "    if (got != size) return nullptr;", "\n}\n\n// FNR3: the game reads", """    if (got == size) {
        slot->bytes = std::move(bytes);
        LOGI("files: %s kept in memory (%llu KB)", x.c_str(), (unsigned long long)(size >> 10));
    } else {
        std::lock_guard guard(lock);
        used -= size;
    }
    });
    return slot->bytes;""")
    begin = text.index("    std::call_once(slot->once, [&] {") + len("    std::call_once(slot->once, [&] {\n")
    end = text.index("    });\n    return slot->bytes;", begin)
    text = text[:begin] + "".join(("    " if l[0] != "#" else "") + l for l in text[begin:end].splitlines(True)) + text[end:]
    text = edit(text, """    auto t0 = std::chrono::steady_clock::now();
    FileBytes cached = write ? nullptr : SmallFile(*f);""", """    std::chrono::steady_clock::time_point t0{};
    if constexpr (logx::kVerbose) t0 = std::chrono::steady_clock::now();
    if (!write && !f->small_checked) {
        f->small = SmallFile(*f);
        f->small_checked = true;
    }
    const auto* cached = write ? nullptr : f->small.get();""")
    text = section(text, "    uint64_t size = f->dir ? 0 : f->entry ? f->entry->size", "    std::memset(HostPtr(out), 0, len);",
                   """    std::lock_guard query_lock(f->io);
    uint64_t size = 0;
    if ((cls == 5 || cls == 34) && !f->dir) {
        // Query once and only for classes that return a size. A path stat
        // on an open, writable Switch file may fail even for a valid handle.
        if (f->entry) size = f->entry->size;
        else if (f->fp && !InGame(f->host.string())) {
            if (std::fflush(f->fp)) {
                IoStatus(iosb, kUnsuccessful, 0);
                return kUnsuccessful;
            }
#ifdef __SWITCH__
            size = OpenSize(f->fp, ec);
#else
            size = HostSize(f->host, ec);
#endif
        } else size = HostSize(f->host, ec);
        if (ec) {
            LOG_FIRST(8, "NtQueryInformationFile: no size for %s (%s)", f->host.string().c_str(), ec.message().c_str());
            IoStatus(iosb, kUnsuccessful, 0);
            return kUnsuccessful;
        }
        LOGD("query %s class %u: size %llu", f->xbox.c_str(), cls, (unsigned long long)size);
    }
""")
    text = edit(text, "HostTime(f->host), f->dir || ec ? 0 : size, f->dir", "HostTime(f->host), size, f->dir")
    text = edit(text, """        case 14:  // position
            f->pos = R64(in);
            break;""", """        case 14: {  // position
            std::lock_guard<std::mutex> lock(f->io);
            f->pos = R64(in);
            break;
        }""")
    text = edit(text, """    if (f->entry && cls != 14 && cls != 4) return kAccessDenied;""", """    auto denied = [&] {
        IoStatus(iosb, kAccessDenied, 0);
        return kAccessDenied;
    };
    if (f->entry && cls != 14 && cls != 4) return denied();""")
    text = edit(text, """        case 20:  // end of file
            if (f->fp) {
                std::lock_guard<std::mutex> lock(f->io);
                std::fflush(f->fp);""", """        case 20:  // end of file
            if (!f->fp || OnGameDisc(*f)) return denied();
            {
                std::lock_guard<std::mutex> lock(f->io);
                if (std::fflush(f->fp)) return denied();""")
    text = edit(text, "                if (cls == 20 || R64(in) < size) {", """                if (ec) return denied();
                if (cls == 20 || R64(in) < size) {""")
    text = edit(text, """                    fs::resize_file(f->host, R64(in), ec);
#endif""", """                    fs::resize_file(f->host, R64(in), ec);
#endif
                    if (ec) return denied();""")

    # Keep the result of the size operation separate from the subsequent time query.
    text = edit(text, "    uint64_t size = 0, time = 116444736000000000ull;", """    uint64_t size = 0, time = 116444736000000000ull;
    std::error_code size_error{};""")
    text = edit(text, """    if (!h.dir) h.size = fs::file_size(p, ec);
    h.time = ToFileTime(fs::last_write_time(p, ec));""", """    if (!h.dir) {
        h.size = fs::file_size(p, h.size_error);
        if (h.size_error) h.size = 0;
    }
    const auto modified = fs::last_write_time(p, ec);
    if (!ec) h.time = ToFileTime(modified);""")
    text = edit(text, "    if (fresh) it->second = StatUncached(p);", "    if (fresh || it->second.size_error) it->second = StatUncached(p);")
    text = edit(text, "OpenSize(FILE* fp, std::error_code& ec)", "OpenSize(FILE* fp, std::error_code& ec, uint64_t* modified = nullptr)")
    text = edit(text, "    return uint64_t(st.st_size);", """    if (modified) *modified = uint64_t(st.st_mtime) * 10000000ull + 116444736000000000ull;
    return uint64_t(st.st_size);""")
    text = edit(text, "HostSize(const fs::path& p, std::error_code& ec)", "HostSize(const fs::path& p, std::error_code& ec, uint64_t* modified = nullptr)")
    text = edit(text, """    ec.clear();
    return s.size;""", """    if (modified) *modified = s.time;
    ec = s.size_error;
    return ec ? uint64_t(-1) : s.size;""")
    text = edit(text, "    if ((cls == 5 || cls == 34)", "    uint64_t modified = 0;\n    if ((cls == 5 || cls == 34)")
    a = text.index("    uint64_t modified = 0;")
    b = text.index("KERNEL_EXPORT(226", a)
    query = text[a:b].replace("Size(f->fp, ec)", "Size(f->fp, ec, &modified)").replace("Size(f->host, ec)", "Size(f->host, ec, &modified)")
    query = edit(query, "FillNetworkInfo(out, HostTime(f->host), size, f->dir)", "FillNetworkInfo(out, f->dir ? HostTime(f->host) : modified, size, f->dir)")
    text = text[:a] + query + text[b:]
    text = section(text, "void FillNetworkInfo(uint32_t out, const fs::path& p)", "void FillNetworkInfo(uint32_t out, const Disc::Entry& e)", """bool FillNetworkInfo(uint32_t out, const fs::path& p) {
    const HostStat s = Stat(p.string());
    if (!s.exists || s.size_error) return false;
    FillNetworkInfo(out, s.time, s.dir ? 0 : s.size, s.dir);
    return true;
}

""")
    text = edit(text, "    size_t i = f->next++;", "    size_t i = f->next;")
    text = edit(text, "    if (len < need) return kBufferTooSmall;", """    if (len < need) {
        IoStatus(iosb, kBufferTooSmall, 0);
        return kBufferTooSmall;
    }""")
    text = edit(text, "    else FillNetworkInfo(out + 8, f->entries[i].path());", """    else if (!FillNetworkInfo(out + 8, f->entries[i].path())) {
        IoStatus(iosb, kUnsuccessful, 0);
        return kUnsuccessful;
    }
    ++f->next;""")
    text = section(text, "    if (t.disc ? !t.entry : t.host.empty() || !Stat(t.host).exists)", "\n    return kSuccess;", """    if (t.disc) {
        if (!t.entry) return kObjectNameNotFound;
        FillNetworkInfo(a[1], *t.entry);
    } else {
        const auto s = t.host.empty() ? HostStat{} : Stat(t.host);
        if (!s.exists) return kObjectNameNotFound;
        if (s.size_error) return kUnsuccessful;
        FillNetworkInfo(a[1], s.time, s.dir ? 0 : s.size, s.dir);
    }""")
    text = edit(text, """    if (auto f = FileFromHandle(a[0]))
        if (f->fp) std::fflush(f->fp);
    IoStatus(a[1], kSuccess, 0);
    return kSuccess;""", """    auto f = FileFromHandle(a[0]);
    uint32_t status = kInvalidHandle;
    if (f) {
        std::lock_guard lock(f->io);
        status = f->fp && std::fflush(f->fp) ? kUnsuccessful : kSuccess;
    }
    IoStatus(a[1], status, 0);
    return status;""")
    return text


def xapi(text, edit):
    text = edit(text, "    input::Pad last;", """    input::Pad last;
    uint64_t serial;""")
    text = edit(text, "    g_handles[h] = {port, 0, {}};", """    static uint64_t next_serial = 0;
    g_handles[h] = {port, 0, {}, ++next_serial};""")
    text = edit(text, """    g_handles.erase(a[0]);
    mem::FreeSystem(a[0]);""", """    if (g_handles.erase(a[0])) mem::FreeSystem(a[0]);""")
    text = edit(text, "HLE_STDCALL(XInputGetState, 2) {\n    uint32_t port;", """HLE_STDCALL(XInputGetState, 2) {
    uint32_t port;
    uint64_t serial;""")
    text = edit(text, """        port = it->second.port;
    }
    input::Pad p = input::Poll(int(port));
    if (!p.connected) return 1167;  // ERROR_DEVICE_NOT_CONNECTED
    std::lock_guard<std::mutex> lock(g_ports_lock);
    Handle& h = g_handles[a[0]];""", """        port = it->second.port;
        serial = it->second.serial;
    }
    input::Pad p = input::Poll(int(port));
    std::lock_guard<std::mutex> lock(g_ports_lock);
    auto it = g_handles.find(a[0]);
    if (it == g_handles.end() || it->second.serial != serial) return 6;
    if (!p.connected) return 1167;
    Handle& h = it->second;""")
    return text


def audio(text, edit):
    text = edit(text, "std::clamp(in[i], -1.0f, 1.0f)", "in[i]")
    text = edit(text, "void ToPcm(", "// The only producer, dsound::Render, clears the entire block and clamps its final mix.\nvoid ToPcm(")
    text = edit(text, "            std::fill(mix.begin(), mix.end(), 0.0f);\n", "")
    text = edit(text, "void Run(std::function<void(float*, uint32_t)> render) {",
                """bool initialized = false, driver = false, started = false;

void Release() {
    if (started) {
        audrvVoiceStop(&g_drv, 0);
        audrenStopAudioRenderer();
    }
    if (driver) audrvClose(&g_drv);
    if (initialized) audrenExit();
    std::free(g_pool);
    g_pool = nullptr;
    initialized = driver = started = false;
}

void Run(std::function<void(float*, uint32_t)> render) {""")
    text = edit(text, "    while (!g_stop) {", "    while (!g_stop && started) {")
    text = edit(text, "            audrvVoiceAddWaveBuf(&g_drv, 0, &w);",
                "            if (!audrvVoiceAddWaveBuf(&g_drv, 0, &w)) { Release(); break; }")
    text = edit(text, "        if (!audrvVoiceIsPlaying", "        if (!started) break;\n        if (!audrvVoiceIsPlaying")
    text = edit(text, """        audrvUpdate(&g_drv);
        audrenWaitFrame();
    }
    g_running = false;""", """        if (R_FAILED(audrvUpdate(&g_drv))) break;
        audrenWaitFrame();
    }
    Release();
    if (!g_stop) {
        // Keep sample counters and packet completions advancing with no device.
        LOGR("audio: switching to silent mixer clock");
        using namespace std::chrono;
        auto next = steady_clock::now();
        while (!g_stop) {
            render(mix.data(), kBlock);
            next += milliseconds(10);
            const auto now = steady_clock::now();
            if (next < now) next = now;
            std::this_thread::sleep_until(next);
        }
    }
    g_running = false;""")
    text = edit(text, """}  // namespace

void StartOutput(std::function<void(float* out, uint32_t frames)> render) {""", """bool OpenOutput() {""")
    text = section(text, "    Result rc = audrenInitialize", "    size_t pool = ", """    if (R_FAILED(audrenInitialize(&cfg))) return false;
    initialized = true;
    if (R_FAILED(audrvCreate(&g_drv, &cfg, 2))) return false;
    driver = true;
""")
    text = edit(text, "    std::memset(g_pool, 0, pool);", "    if (!g_pool) return false;\n    std::memset(g_pool, 0, pool);")
    text = edit(text, "    audrvMemPoolAttach(&g_drv, id);", "    if (id < 0 || !audrvMemPoolAttach(&g_drv, id)) return false;")
    text = section(text, "    audrvDeviceSinkAdd", "    audrvVoiceSetDestinationMix",
                   """    if (audrvDeviceSinkAdd(&g_drv, AUDREN_DEFAULT_DEVICE_NAME, 2, kSink) < 0 ||
        R_FAILED(audrvUpdate(&g_drv)) || !audrvVoiceInit(&g_drv, 0, 2, PcmFormat_Int16, kRate) ||
        R_FAILED(audrenStartAudioRenderer())) return false;
    started = true;
""")
    text = section(text, "    g_running = true;", "// bounded,", """    return true;
}

}  // namespace

void StartOutput(std::function<void(float* out, uint32_t frames)> render) {
    if (g_running.exchange(true)) return;
    g_stop = false;
    if (OpenOutput()) LOGI("audio: stereo output, %u frame blocks", kBlock);
    else Release();
    std::thread(Run, std::move(render)).detach();
}

""")
    text = edit(text, "    if (!g_running) audrvVoiceStop(&g_drv, 0);\n", "")
    return text
