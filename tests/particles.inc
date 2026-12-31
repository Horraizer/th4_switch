// Compiled only in the silent PC host, inside the actual D3D8 translation unit.
namespace {
using Words = std::vector<uint32_t>;
struct PacketProbe final : gpu::Backend {
    Words vertices, draws, modes;
    bool ok = true;
    unsigned clears = 0;
    bool Init(uint32_t, uint32_t) override { return true; }
    void Clear(const gpu::State& s, uint32_t, const uint8_t*, uint32_t, uint32_t expected, float, uint32_t) override {
        ++clears;
        ok &= !!s.textures[0] && R32(s.textures[0]+4) == 0x10000;
        ok &= !!s.palettes[0] && R32(s.palettes[0]+4) == 0x10000;
        ok &= !!s.textures[1] && R32(s.textures[1]+4) == expected;
        ok &= !!s.streams[1].vb && R32(s.streams[1].vb+4) == expected;
    }
    void Copy(const gpu::Surface&, const gpu::Surface&, uint32_t, uint32_t, uint32_t) override {}
    void Present(const gpu::Surface&) override {}
    void Sync(uint32_t, uint32_t) override {}
    void SyncLate(uint32_t) override {}
    void Flush() override {}
    void SetGamma(const uint8_t*) override {}
    void Draw(const gpu::State& s, uint32_t prim, uint32_t start, uint32_t count, const uint8_t* ip) override {
        gpu::Assembled a;
        draws.push_back(count);
        modes.push_back(s.simple[0x304 / 4]);
        if (!gpu::Assemble(s, prim, start, count, ip, a) || a.buffer_count != 1 ||
            (prim == 5 ? a.native_prim != 0 || a.topology != gpu::Topology::Triangles : a.native_prim != 8) || a.buffers[0].bytes != count * s.streams[0].stride || a.draw_count != count) {
            ok = false;
            return;
        }
        size_t off = vertices.size();
        vertices.resize(off + a.buffers[0].bytes / 4);
        std::memcpy(vertices.data() + off, a.buffers[0].src, a.buffers[0].bytes);
    }
};
}
int CheckParticlePackets() {
    if (!mem::Init()) return 2;
    kernel::g_base = mem::Base();
    mem::ReserveImage(0x10000, 0x300000);
    gpu::g_native_polygons = true;
    gpu::g_packed_strides = true;
    gpu::g_draw_copy = true;
    gpu::g_track_state = false;
    int bad = 0;
    for (bool threaded : {false, true}) {
        auto inner = std::make_unique<PacketProbe>();
        auto* probe = inner.get();
        g_backend = std::move(inner);
        if (threaded) g_backend = gpu::CreateThreadedBackend(std::move(g_backend));
        if (threaded) {
            // More than a header ring of new copies. Slot 4 stays live through a full wrap.
            gpu::State state;
            for (uint32_t slot=0; slot<27; ++slot) {
                uint32_t h = 0x180000 + slot*64;
                W32(h, slot<4 || slot>=24 ? 0x40001 : slot<8 ? 0x30001 : 1);
                W32(h+4, 0x10000);
                if (slot < 4) state.textures[slot] = h;
                else if (slot < 8) state.palettes[slot-4] = h;
                else if (slot < 24) state.streams[slot-8].vb = h;
                else if (slot == 24) state.rt.header = h;
                else if (slot == 25) state.zs.header = h;
            }
            for (uint32_t i=0; i<2050; ++i) {
                const uint32_t data = 0x20000 + i*64;
                for (uint32_t slot=1; slot<27; ++slot) if (slot != 4) W32(0x180004 + slot*64, data);
                state.textures[1] = 0x180000 + (i%19 ? 1 : 26)*64;
                state.streams[2].stride = i % 7;
                state.simple[i%2048] ^= 1;
                state.vsc[i%192][i%4] = float(i);
                g_backend->Clear(state, 0, nullptr, 0, data, 1, 0);
                if (i == 1700) g_backend->Copy(state.rt, state.zs, 64, 0x190000, 0x1a0000);
            }
            g_backend->Flush();
            const bool ok = probe->clears == 2050 && probe->ok;
            std::printf("%s queue header ring, clears %u\n", ok ? "PASS" : "FAIL", probe->clears);
            bad += !ok;
        }
        Words commands, expected;
        constexpr uint32_t start = 0x200000;
        auto packet = [&](uint32_t tag, uint32_t n = 24) {
            commands.insert(commands.end(), {0x417FC, 8, 0x40001818u | n << 18});
            for (uint32_t i = 0; i < n; i++) {
                commands.push_back(tag * 4096 + i);
                expected.push_back(commands.back());
            }
            commands.insert(commands.end(), {0x417FC, 0});
        };
        auto send = [&] {
            size_t n = commands.size() * 4;
            std::memcpy(HostPtr(start), commands.data(), n);
            d3d::DrainPush(start, start + uint32_t(n));
            std::memset(HostPtr(start), 0xcc, n);
            commands.clear();
        };
        auto check = [&](const char* name, Words counts, Words modes = {}) {
            if (!commands.empty()) send();
            g_backend->Flush();
            bool ok = probe->ok && expected == probe->vertices && counts == probe->draws &&
                      (modes.empty() || modes == probe->modes);
            std::printf("%s %s %-18s calls %zu/%zu bytes %zu/%zu\n",
                        ok ? "PASS" : "FAIL", threaded ? "queue" : "plain", name,
                        probe->draws.size(), counts.size(), probe->vertices.size()*4, expected.size()*4);
            if (!ok) ++bad;
            probe->draws.clear();
            probe->modes.clear();
            probe->vertices.clear();
            probe->ok = true;
            expected.clear();
            gpu::TouchSimple(g_state, 0x304 / 4);
            g_state.simple[0x304 / 4] = 0;
        };
        g_state.vs_handle = 0x142;
        packet(1);
        check("single", {4});
        packet(2); packet(3); packet(4);
        check("three_adjacent", threaded ? Words{12} : Words{4,4,4});
        packet(5);
        commands.insert(commands.end(), {0x40304, 1});
        packet(6);
        commands.insert(commands.end(), {0x40304, 0});
        packet(7);
        check("blend_A_B_A", {4,4,4}, {0,1,0});
        packet(8);
        commands.push_back(0xFFFFFFFF);
        packet(9);
        check("mixed_recovery", threaded ? Words{8} : Words{4,4});
        commands.push_back(0xFFFFFFFF);
        packet(10);
        check("lost_prefix", {4});
        commands.push_back(0xFFFFFFFF);
        packet(41, 18); expected.clear();
        check("incomplete_quad", {});
        packet(11); commands.pop_back(); expected.clear();
        check("truncated", {});
        packet(12); send();
        gpu::MarkDirty(0x1F0000);
        packet(13);
        check("lock_barrier", {4,4});
        g_state.vs_handle = 0x144;
        packet(14,28); packet(15,28);
        check("screen_quads", threaded ? Words{8} : Words{4,4});
        g_state.vs_handle = 0x142;
        gpu::g_draw_copy = false;
        packet(16); packet(17);
        check("copy_disabled", {4,4});
        gpu::g_draw_copy = true;
        gpu::TouchSimple(g_state, gpu::kMCountEnable >> 2);
        g_state.simple[gpu::kMCountEnable >> 2] = 1;
        packet(18); packet(19);
        check("counting", {4,4});
        gpu::TouchSimple(g_state, gpu::kMCountEnable >> 2);
        g_state.simple[gpu::kMCountEnable >> 2] = 0;
        for (uint32_t i = 1; i <= 1025; i++) packet(i);
        check("split_bound", threaded ? Words{4096,4} : Words(1025,4));
        g_state.textures[0] = 0x1F8000;
        W32(0x1F8000, 0x40001);
        W32(0x1F8004, 0x123000);
        packet(20); send();
        W32(0x1F8004, 0x124000);
        packet(21);
        check("texture_repoint", {4,4});
        packet(22); packet(23);
        check("texture_unchanged", threaded ? Words{8} : Words{4,4});
        g_state.rt = {0x1F9000, 0x124000, 0, 0};
        W32(0x1F9000, 0x50001);
        W32(0x1F9004, 0x124000);
        packet(24); packet(25);
        check("rt_feedback", {4,4});
        g_state.rt = {};
        g_state.textures[0] = 0;
        packet(26); send();
        g_backend->ClearReport();
        packet(27);
        check("report_barrier", {4,4});
        gpu::TouchVsc(g_state, 1);
        g_state.vsc[1][0] = 0;
        packet(28); send();
        gpu::TouchVsc(g_state, 1);
        g_state.vsc[1][0] = 1;
        packet(29);
        check("constant_change", {4,4});
        for (uint32_t i : {0u, 1023u, 1024u, 2047u}) {
            packet(50); send();
            WriteSimple(i, g_state.simple[i] ^ 1);
            packet(51);
            check("simple_boundary", {4,4});
        }
        for (uint32_t i : {0u, 31u, 32u, 191u}) {
            packet(52); send();
            gpu::TouchVsc(g_state, i);
            g_state.vsc[i][3] += 2.f;
            packet(53);
            check("vsc_boundary", {4,4});
        }
        packet(30);
        commands[2] = 0x40001818 | (12 << 18);
        commands.insert(commands.begin() + 15, commands[2]);
        check("split_array", {4});
        packet(31, 48);
        for (uint32_t i = 0; i < 29; i++) {
            const uint32_t nested = i == 0 || i == 27 ? 0x417FCu : i == 1 ? 8u :
                i == 2 ? (0x40001818u | (24 << 18)) : 0u;
            commands[i+3] = expected[i] = nested;
        }
        check("payload_not_header", {8});
        packet(32); send();
        g_state.vs_handle = 0x144;
        packet(33,28);
        check("format_change", {4,4});
        g_state.vs_handle = 0x142;
        X86Context ctx{};
        W32(0x122E10, kDevice);
        extern void PushAlloc(X86Context&, uint8_t*);
        extern void DrawDrain(X86Context&, uint8_t*);
        const auto hook = [&](uint32_t tag, bool kick, bool walk) {
            W32(kDevice, start);
            W32(kDevice+4, start + 0x10000);
            if (walk) {
                g_walk = g_scratch_push = start;
                g_scratch_size = 0x10000;
            }
            PushAlloc(ctx, kernel::g_base);
            packet(tag);
            std::memcpy(HostPtr(start), commands.data(), commands.size()*4);
            const uint32_t tail = start + uint32_t(commands.size()) * 4;
            W32(kDevice, tail);
            commands.clear();
            if (kick) PushKick(ctx, kernel::g_base);
            else DrawDrain(ctx, kernel::g_base);
            d3d::DrainLibPushFrame();
            if (walk) Walk(tail);
        };
        hook(34, true, false);
        check("kick_then_swap", {4});
        hook(35, false, false);
        check("drain_then_swap", {4});
        hook(36, false, true);
        check("scratch_overlap", {4});
        d3d::DrainLibPushFrame();
        check("unchanged_swap", {});
        hook(37, true, true);
        check("rewound_same_addr", {4});
        // Real 4928 path: the game calls its allocator, then the mapped
        // EndPush, without HLE BeginPush. Do not fabricate the committed tail.
        auto finish = [&](int kind) {
            const bool sparks = kind == 1 || kind == 2;
            const uint32_t at = start + 8;
            g_walk = g_scratch_push = start;
            g_scratch_size = 0x10000;
            W32(kDevice, start);
            W32(kDevice + 4, start + 0xF000);
            PushAlloc(ctx, kernel::g_base);
            W32(kDevice, at);
            W32(start, 0x40304);
            W32(start + 4, 1);
            PushAlloc(ctx, kernel::g_base);
            g_state.vs_handle = sparks ? 0x42 : 0x142;
            if (sparks) {
                const uint32_t block = kind == 1 ? 336 : 2016;
                packet(51, block);
                commands[1] = 5;
                if (kind == 2) {
                    commands.resize(commands.size() - 2);
                    commands.push_back(0x40001818u | (336 << 18));
                    for (uint32_t i = 0; i < 336; ++i)
                        commands.push_back(expected.emplace_back(52 * 4096 + i));
                    commands.insert(commands.end(), {0x417FC, 0});
                }
            } else packet(50);
            std::memcpy(HostPtr(at), commands.data(), commands.size()*4);
            uint32_t end = at + uint32_t(commands.size()) * 4;
            commands.clear();
            if (kind == 3) end = start + 0x10004;
            if (kind == 4) end -= 4;
            if (kind == 5) end -= 1;
            if (kind == 6) end = start;
            ctx.esp = 0x1E0000;
            W32(ctx.esp, sparks ? 0x47F7A : 0x45A91);
            W32(ctx.esp+4, end);
            GUEST(D3DDevice_EndPush)(ctx, kernel::g_base);
            if (ctx.eax != end) {
                std::printf("FAIL EndPush return %x expected %x\n", ctx.eax, end);
                probe->ok = false;
            }
            Walk(R32(kDevice));
            DrawDrain(ctx, kernel::g_base);
            PushKick(ctx, kernel::g_base);
            d3d::DrainLibPushFrame();
            if (kind >= 3) {
                expected.clear();
                check("invalid_end", {});
            } else if (!sparks) check("blood_end", {4}, {1});
            else if (kind == 1) check("sparks_end", {84}, {1});
            else check("sparks_split_end", {588}, {1});
        };
        for (int kind = 0; kind <= 6; ++kind) finish(kind);
        finish(0);
        auto prewalk = [&](bool mixed) {
            W32(kDevice, start);
            PushAlloc(ctx, kernel::g_base);
            commands.insert(commands.end(), {0x40304,1});
            if (mixed) commands.push_back(0xFFFFFFFF);
            packet(38);
            std::memcpy(HostPtr(start), commands.data(), commands.size()*4);
            const auto end = start + uint32_t(commands.size()) * 4;
            W32(kDevice, end);
            commands.clear();
            Walk(end);
            PushKick(ctx, kernel::g_base);
            d3d::DrainLibPushFrame();
            check(mixed ? "mixed_prewalk" : "ordered_prewalk", {4}, {1});
        };
        prewalk(false);
        prewalk(true);
        // Unknown prefix, validated packet, then a blend change and a
        // split array. The latter two are only visible to an ordered parser.
        auto replay = [&](bool scratch, bool small, bool split, bool cross, bool mixed, bool swapOnly = false) {
            g_lib_seg_base = g_lib_seg_end = g_lib_high = g_lib_next = 0;
            g_walk = g_scratch_push = g_scratch_size = 0;
            const uint32_t threshold = start + (cross ? 64 : 0xF000);
            if (scratch) {
                g_scratch_push = threshold - 0xF000;
                g_walk = start;
                g_scratch_size = 0x10000;
            }
            W32(kDevice, start);
            W32(kDevice + 4, threshold);
            PushAlloc(ctx, kernel::g_base);
            g_state.vs_handle = small ? 0x42 : 0x142;
            uint32_t words = small ? 16 : 24;
            if (cross) commands.insert(commands.end(), {0x40304,1});
            if (mixed) commands.push_back(0xFFFFFFFF);
            packet(39, words);
            if (!cross && !small) {
                commands.insert(commands.end(), {0x40304,1});
                size_t base = commands.size();
                packet(40);
                if (split) {
                    commands[base + 2] = 0x40001818 | (12 << 18);
                    commands.insert(commands.begin() + base + 15, 0x40001818 | (12 << 18));
                }
            }
            std::memcpy(HostPtr(start), commands.data(), commands.size() * 4);
            uint32_t tail = start + uint32_t(commands.size()) * 4;
            commands.clear();
            W32(kDevice, tail);
            if (scratch && !swapOnly) Walk(tail);
            if (!swapOnly) PushKick(ctx, kernel::g_base);
            d3d::DrainLibPushFrame();
            if (swapOnly) {
                g_backend->Flush();
                probe->ok &= probe->draws.size() == 1;
                PushKick(ctx, kernel::g_base);
            }
            if (cross) check(swapOnly ? "threshold_swap" : mixed ? "threshold_mixed" : "threshold_walk", {4}, {1});
            else if (small) check(scratch ? "short_walk" : "short_drain", {4}, {0});
            else check(scratch ? (split ? "resume_split_walk" : "resume_walk") :
                                 (split ? "resume_split_drain" : "resume_drain"), {4,4}, {0,1});
        };
        for (bool scratch : {false, true}) {
            replay(scratch, false, false, false, true);
            replay(scratch, false, true, false, true);
            replay(scratch, true, false, false, true);
        }
        replay(true, false, false, true, false);
        replay(true, false, false, true, true);
        replay(true, false, false, true, false, true);
        g_walk = g_scratch_push = g_scratch_size = 0;
        g_lib_seg_base = g_lib_seg_end = g_lib_high = 0;
        PushKick(ctx, kernel::g_base);
        g_backend.reset();
    }
    std::printf("particle cases, failures %d\n", bad);
    return bad ? 1 : 0;
}
