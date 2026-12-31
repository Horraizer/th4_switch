"""Checks on allocation and retirement shared by the guest and the NX overlay."""


def runtime(path, source, edit):
    def patch(before, after):
        nonlocal source
        source = edit(source, before, after)

    if path in ("kernel/memory.h", "kernel/memory.cpp"):
        patch("void ReserveImage(", "bool ReserveImage(")
        patch("void FreeContiguous(uint32_t va)",
              "uint32_t ReplaceAudioBuffer(uint32_t old, uint32_t size);\nvoid FreeContiguous(uint32_t va)")
    if path == "kernel/memory.cpp":
        patch("void FreeContiguous(uint32_t va) {", """// During a resize the old pages may be the only space for the new buffer.
uint32_t ReplaceAudioBuffer(uint32_t old, uint32_t size) {
    if (!size || size > kPhysicalSize) return 0;
    std::lock_guard<std::recursive_mutex> lock(g_lock);
    if (!old) return AllocContiguous(size, 0, 0xFFFFFFFF, 4);
    const uint32_t before = g_contig.SizeOf(old);
    if (!before) return 0;
    if (((size + kPage - 1) & ~(kPage - 1)) == before) {
        std::memset(g_base + old, 0, before);
        return old;
    }
    // Only release the range metadata. No other thread can claim the pages
    // while we hold g_lock. A failed allocation did not touch the contents.
    g_contig.Free(old);
    const uint32_t addr = AllocContiguous(size, 0, 0xFFFFFFFF, 4);
    if (!addr) g_contig.Alloc(before, kPage, old, old + before - 1, false);
    return addr;
}

void FreeContiguous(uint32_t va) {""")
        patch("    g_user.Remove(b, e - b);", """    if (!size || uint64_t(base) + size > kUserHigh || e <= b ||
        !g_user.IsFree(b, e - b) || !Commit(b, e - b)) return false;
    g_user.Remove(b, e - b);""")
        patch("    Commit(b, e - b);", "    return true;")
        patch("    bool reserve = type & kMemReserve;", """    if (uint64_t(base) + size > kUserHigh) return 0xC0000017;
    const uint32_t input_base = base, input_size = size;
    bool reserve = type & kMemReserve;""")
        patch("        Commit(first, end - first);", """        if (!Commit(first, end - first)) {
            if (reserve) {
                g_reserved.erase(start);
                g_user.Release(start, size);
                base = input_base;
                size = input_size;
            }
            return 0xC0000017;
        }""")
        patch("    uint32_t end = size ? (base + size + kPage", """    if (uint64_t(base) + size > uint64_t(start) + r->size) return 0xC0000018;
    uint32_t end = size ? (base + size + kPage""")
        patch("    size = (size + kPage - 1) & ~(kPage - 1);",
              "    if (size > kPhysicalSize) return 0;\n    size = (size + kPage - 1) & ~(kPage - 1);")
        patch("    size = (size + 15) & ~15u;", "    if (size > kSystemSize) return 0;\n    size = (size + 15) & ~15u;")
        patch("    size = (size + 0xFFFF) & ~0xFFFFu;",
              "    if (!size || size > kStackSize - 0x10000) return 0;\n    size = (size + 0xFFFF) & ~0xFFFFu;")
        patch("    Commit(a + 0x10000, size);", """    if (!Commit(a + 0x10000, size)) {
        g_stacks.Free(a);
        return 0;
    }""")
        for pool in ("g_contig", "g_system"):
            anchor = "    Commit(a, size);"
            if anchor not in source:
                raise ValueError("Missing allocation site")
            source = source.replace(anchor, "    if (!Commit(a, size)) { " + pool + ".Free(a); return 0; }", 1)
    if path == "kernel/boot.cpp":
        patch("    mem::ReserveImage(img.base, img.image_size);", """    if (!mem::ReserveImage(img.base, img.image_size)) {
        LOGE("boot: could not back the title image");
        return false;
    }""")
        patch("    StartThread(t);", """    if (!t || !StartThread(t)) {
        LOGE("boot: could not start the title thread");
        return false;
    }""")
    if path in ("kernel/kernel.h", "kernel/threads.cpp"):
        patch("void StartHostThread(", "bool StartHostThread(")
    if path == "kernel/kernel.h":
        patch("void StartThread(ThreadRef t);", "bool StartThread(ThreadRef t);\nvoid UnbindFailedThread(Thread& t);")
    if path == "kernel/objects.cpp":
        patch('        g_dpc_thread = true;\n        StartHostThread("dpc",', '        g_dpc_thread = StartHostThread("dpc",')
        patch("ObjectRef FromPointer(uint32_t guest) {", """// Only for a thread whose host entry never started.
void UnbindFailedThread(Thread& t) {
    std::lock_guard<std::mutex> lock(g_ptr_lock);
    auto it = g_by_ptr.find(t.ethread);
    if (it != g_by_ptr.end() && it->second.obj.get() == &t) g_by_ptr.erase(it);
}

ObjectRef FromPointer(uint32_t guest) {""")
    if path == "kernel/threads.cpp":
        patch("void SetupGuestBlocks(", """// ETHREAD remains addressable after exit for waits and object references.
void DropExecutionBlocks(Thread& t) {
    if (t.stack_top) mem::FreeStack(t.stack_top);
    if (t.kpcr) mem::FreeSystem(t.kpcr);
    t.stack_top = t.kpcr = t.tls = 0;
    t.ctx = nullptr;
}

void DropUnstartedThread(Thread& t) {
    UnbindFailedThread(t);
    DropExecutionBlocks(t);
    mem::FreeSystem(t.ethread);
}

bool SetupGuestBlocks(""")
        patch("    tls_size = (tls_size + 3) & ~3u;", """    if (uint64_t(stack_size) + tls_size + 0x1003 > mem::kStackSize) return false;
    tls_size = (tls_size + 3) & ~3u;""")
        patch("    // TLS sits", """    if (!t.stack_top || !t.kpcr || !t.ethread) {
        DropExecutionBlocks(t);
        if (t.ethread) mem::FreeSystem(t.ethread);
        return false;
    }
    // TLS sits""")
        patch("    W32(e + 0x12C, t.id);", "    W32(e + 0x12C, t.id);\n    return true;")
        patch("void Spawn(std::function<void()> fn) {", "bool Spawn(std::function<void()> fn) {")
        patch("    auto* f = new std::function<void()>(std::move(fn));",
              "    auto* f = new (std::nothrow) std::function<void()>(std::move(fn));\n    if (!f) return false;")
        patch("    if (h) ::CloseHandle(h);", "    if (!h) { delete f; return false; }\n    ::CloseHandle(h);")
        patch("    pthread_attr_init(&attr);\n    pthread_attr_setstacksize(&attr, 64u << 20);", """    if (pthread_attr_init(&attr) != 0) { delete f; return false; }
    if (pthread_attr_setstacksize(&attr, 64u << 20) != 0) {
        pthread_attr_destroy(&attr);
        delete f;
        return false;
    }""")
        patch("    pthread_create(&th,", "    const int result = pthread_create(&th,")
        patch("    pthread_detach(th);\n    pthread_attr_destroy(&attr);\n#endif", """    pthread_attr_destroy(&attr);
    if (result != 0) { delete f; return false; }
    pthread_detach(th);
#endif
    return true;""")
        patch("    SetupGuestBlocks(*t, stack_size, tls_size);", "    if (!SetupGuestBlocks(*t, stack_size, tls_size)) return {};")
        patch("void StartThread(ThreadRef t) {", "bool StartThread(ThreadRef t) {")
        patch("    Spawn([t] {", "    if (Spawn([t] {")
        patch("""        Unregister(t.get());
        t_current.reset();
    });""", """        Unregister(t.get());
        DropExecutionBlocks(*t);
        t_current.reset();
    })) return true;
    Unregister(t.get());
    {
        std::lock_guard<std::mutex> lock(g_start_lock);
        g_start.erase(t.get());
    }
    DropUnstartedThread(*t);
    return false;""")
        patch("    SetupGuestBlocks(*t, 0x20000, 0x100);", """    if (!SetupGuestBlocks(*t, 0x20000, 0x100)) {
        LOGE("thread: no guest memory for %s", name);
        return false;
    }""")
        patch("    Spawn([t, fn, n] {", "    if (!Spawn([t, fn, n] {")
        patch("        fn(ctx);\n        t_current.reset();\n    });", """        fn(ctx);
        DropExecutionBlocks(*t);
        t_current.reset();
    })) {
        DropUnstartedThread(*t);
        LOGE("thread: could not start %s", name);
        return false;
    }
    return true;""")
        patch("        Unregister(t);", "        Unregister(t);\n        DropExecutionBlocks(*t);")
    if path == "kernel/xboxkrnl.cpp":
        for h, i in [("handle_out", "id_out"), ("a[0]", "a[1]")]:
            patch(f"""    if ({h}) W32({h}, NewHandle(t));
    if ({i}) W32({i}, t->id);
    StartThread(t);""", f"""    if (!t) return kNoMemory;
    const uint32_t handle = {h} ? NewHandle(t) : 0;
    if ({h}) W32({h}, handle);
    if ({i}) W32({i}, t->id);
    if (!StartThread(t)) {{
        if (handle) CloseHandle(handle);
        if ({h}) W32({h}, 0);
        if ({i}) W32({i}, 0);
        return kNoMemory;
    }}""")
    if path == "xdk/d3d8.cpp":
        patch('        if (!started) StartHostThread("vertical blank", VerticalBlank);\n        started = true;',
              '        if (!started) started = StartHostThread("vertical blank", VerticalBlank);')
    if path == "xdk/dsound.cpp":
        patch("""    if (g_started) return;
    g_started = true;
    audio::StartOutput(Render);""", """    static bool pumping = false;
    if (pumping) return;
    if (!g_started) {
        g_started = true;
        audio::StartOutput(Render);
    }""")
        patch('    StartHostThread("dsound",', '    pumping = StartHostThread("dsound",')
        patch("    uint32_t obj = mem::AllocSystem(0x40);\n    std::memset(HostPtr(obj), 0, 0x40);",
              "    uint32_t obj = mem::AllocSystem(0x40);\n    if (!obj) return 0x8007000Eu;\n    std::memset(HostPtr(obj), 0, 0x40);")
        patch("        v.bytes = v.play_len = v.loop_len = bytes;", """        if (!v.owned) {
            g_voices.erase(obj);
            mem::FreeSystem(obj);
            return 0x8007000Eu;
        }
        v.bytes = v.play_len = v.loop_len = bytes;""")
        patch("    // the library frees its own memory, and makes it again for a size with no data", """    // Keep the previous playable buffer until its replacement exists.
    const uint32_t next = !a[1] && a[2] ? mem::ReplaceAudioBuffer(v.owned, a[2]) : 0;
    if (!a[1] && a[2] && !next) return 0x8007000Eu;""")
        patch("    if (v.owned && v.owned != a[1]) {", "    if (!next && v.owned && v.owned != a[1]) {")
        patch("    if (!a[1] && a[2]) v.data = v.owned = mem::AllocContiguous(a[2], 0, 0xFFFFFFFF, 4);",
              "    if (next) v.data = v.owned = next;")
    return source


def deko(source, edit):
    def patch(before, after):
        nonlocal source
        source = edit(source, before, after)

    # A new view at the same address can have a different row stride.
    patch("it->second.gw != gw || it->second.gh != gh)",
          "it->second.gw != gw || it->second.gh != gh || it->second.gfmt != s.format)")
    patch("it->second.gw == gw && it->second.gh == gh)",
          "it->second.gw == gw && it->second.gh == gh && it->second.gfmt == s.format)")
    patch("        uint64_t delivered = 0;", "        uint64_t delivered = 0, discarded = 0;")
    patch("bool finished = l.work[i] && l.work[i] <= done;", "bool finished = l.work[i] > l.discarded && l.work[i] <= done;")
    patch("void DekoBackend::Discard(uint32_t data) {\n    DK_GATE();", """void DekoBackend::Discard(uint32_t data) {
    DK_GATE();
    if (!late_.empty()) {
        std::lock_guard lock(late_lock_);
        auto pending = late_.find(data);
        if (pending != late_.end()) {
            for (uint64_t w : pending->second.work)
                pending->second.discarded = std::max(pending->second.discarded, w);
        }
    }""")
    patch("    Retire(it->second.fb);", """    Retire(it->second.fb);
    if (!it->second.depth && !late_.empty()) {
        std::lock_guard lock(late_lock_);
        auto pending = late_.find(it->second.data);
        if (pending != late_.end()) {
            Late& l = pending->second;
            // A queued copy can still belong to the open command list.
            for (uint64_t w : l.work)
                if (w > completed_) { Submit(true); break; }
            for (DkMemBlock b : l.rb) if (b) device_.DestroyBlock(b);
            Retire(l.down);
            late_.erase(pending);
        }
    }""")
    patch("        core_.WaitGpu();\n        for (DkMemBlock& b : l.rb)",
          "        for (uint64_t w : l.work)\n            if (w > completed_) { Submit(true); break; }\n        for (DkMemBlock& b : l.rb)")
    patch("        dkMemBlockFlushCpuCache(l.rb[slot],", "        if (!l.rb[slot]) return;\n        dkMemBlockFlushCpuCache(l.rb[slot],")
    patch("    im.desc = NewDescriptor(im);\n    return true;", """    im.desc = NewDescriptor(im);
    if (!im.desc) {
        Retire(im);
        return false;
    }
    return true;""")
    patch("        slot = next_desc_++;", """        if (next_desc_ >= core_.config().image_descriptors) {
            LOGE("deko3d: out of image descriptors");
            return 0;
        }
        slot = next_desc_++;""")
    patch("    if (!u) return false;\n    for (uint32_t y = 0; y < h; y++) std::memcpy",
          "    if (!u) { Retire(im); return false; }\n    for (uint32_t y = 0; y < h; y++) std::memcpy")
    patch("        if (b.src && b.bytes) std::memcpy(v.cpu,", "        if (!v) return;\n        if (b.src && b.bytes) std::memcpy(v.cpu,")
    patch("        ib = Reserve(ibytes, 4);", "        ib = Reserve(ibytes, 4);\n        if (!ib) return;")
    patch("        std::memset(u.cpu, 0, im->layers * 4);", "        if (!u) return false;\n        std::memset(u.cpu, 0, im->layers * 4);")
    patch("    Upload u = Reserve(256 * 4, 256);", "    Upload u = Reserve(256 * 4, 256);\n    if (!u) { ramp_dirty_ = true; return; }")
    patch("""        std::vector<uint32_t> words(size_t(f.tellg()) / 4);
        f.seekg(0);
        f.read(reinterpret_cast<char*>(words.data()), std::streamsize(words.size() * 4));""", """        const std::streamoff bytes = f.tellg();
        if (!f || bytes < 20 || bytes % 4) { ++failed; continue; }
        std::vector<uint32_t> words(size_t(bytes) / 4);
        f.seekg(0);
        if (!f.read(reinterpret_cast<char*>(words.data()), bytes)) { ++failed; continue; }""")
    return source


def hooks(source, edit):
    a = source.index("    auto plausible = ", source.index("void ListInsertGuard("))
    b = source.index("    static int s_logged", a)
    return source[:a] + """    auto plausible = [](uint32_t v, uint32_t last) {
        return v >= mem::kUserLow && v <= UINT32_MAX - last &&
               mem::IsCommitted(v) && mem::IsCommitted(v + last);
    };
    const uint32_t node = kernel::R32(ctx.esp + 4);
    const uint32_t list = ctx.ecx;
    const bool bad_list = !plausible(list, 7);
    const uint32_t tail = bad_list ? 0 : kernel::R32(list + 4);
    if (!bad_list && plausible(node, 11) && (!tail || plausible(tail, 7))) return;
    // The generated caller recognizes the sentinel and returns before writing.
    ctx.ecx = 0;
""" + source[b:]


def guarded_insert(source):
    anchor = "ListInsertGuard(ctx, base);"
    if source.count(anchor) != 1 or "00028F57 ret 0x04" not in source:
        raise ValueError("Unexpected list insertion ABI")
    guarded = anchor + " if (!ctx.ecx) { ctx.eax = 0; ctx.esp += 8; return; }"
    return source if guarded in source else source.replace(anchor, guarded)
