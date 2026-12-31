"""Reuse fixed transform results and already resolved pixel shader keys across state deltas."""


def deko(text, edit):
    text = edit(text, "            FillTransformConstants(s, size, c);",
                "            transform_memo_.Fill(s, size, c);")
    text = edit(text, "    struct PixelMemo {", "    struct PixelMemo {\n        PixelKey key{};")
    text = edit(text, "    } pixel_memo_;", """    } pixel_memo_;
    // CPU values only. A slot change still goes through ConstantsReused.
    struct TransformMemo {
        bool valid = false;
        GuestExtent extent{};
        Viewport viewport{};
        using Matrix = std::array<float, 16>;
        Matrix world, camera[2], texture[4];
        float wvp[16], wv[16], wvn[16], tm[4][16];

        void Fill(const State& s, GuestExtent size, DrawConstants& c) {
            static_assert(kTsProjection == kTsView + 1);
            const auto* tr = s.transforms.data();
            if (valid && size.w == extent.w && size.h == extent.h &&
                !std::memcmp(&viewport, &s.viewport, sizeof(viewport)) &&
                !std::memcmp(&world, tr + kTsWorld, sizeof(world)) &&
                !std::memcmp(camera, tr + kTsView, sizeof(camera)) &&
                !std::memcmp(texture, tr + kTsTexture0, sizeof(texture))) {
                std::memcpy(c.wvp, wvp, sizeof(wvp));
                std::memcpy(c.wv, wv, sizeof(wv));
                std::memcpy(c.wvn, wvn, sizeof(wvn));
                std::memcpy(c.tm, tm, sizeof(tm));
                return;
            }
            FillTransformConstants(s, size, c);
            extent = size;
            std::memcpy(&viewport, &s.viewport, sizeof(viewport));
            std::memcpy(&world, tr + kTsWorld, sizeof(world));
            std::memcpy(camera, tr + kTsView, sizeof(camera));
            std::memcpy(texture, tr + kTsTexture0, sizeof(texture));
            std::memcpy(wvp, c.wvp, sizeof(wvp));
            std::memcpy(wv, c.wv, sizeof(wv));
            std::memcpy(wvn, c.wvn, sizeof(wvn));
            std::memcpy(tm, c.tm, sizeof(tm));
            valid = true;
        }
    } transform_memo_;""")
    return edit(text, """        sh.pkey = Hash(&pk, sizeof(pk));
        EnsurePixelShader(pk, sh);""", """        // A texture or transform change can leave the entire shader key intact.
        // A missing module must still follow the normal lookup path.
        if (pixel_memo_.ps && !std::memcmp(&pixel_memo_.key, &pk, sizeof(pk))) {
            sh.pkey = pixel_memo_.pkey;
            sh.ph = pixel_memo_.ph;
            sh.ps = pixel_memo_.ps;
        } else {
            sh.pkey = Hash(&pk, sizeof(pk));
            EnsurePixelShader(pk, sh);
            std::memcpy(&pixel_memo_.key, &pk, sizeof(pk));
        }""")
