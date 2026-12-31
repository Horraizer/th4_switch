"""Retain CPU draw constants, clearing only fields not fully overwritten."""


def deko(text, edit):
    text = edit(text, "    struct LastConstants {", """    // Render-thread scratch only. ConstantsReused still compares and uploads
    // the complete active range and owns its own copy across command slots.
    struct DrawScratch {
        DrawConstants data{};
        uint32_t colors[16]{}, final_colors[2]{};
        bool valid = false, lit = false;

        void Begin(bool fixed, uint32_t types) {
            // The unused lanes of ext, bumpl and mat stay zero from construction.
            // Full writes cover surface (except point size), bump, vattr and
            // fixed matrices. Texture and fog helpers may omit entire entries.
            data.surf[3] = 0;
            std::memset(data.fog, 0, sizeof(data.fog));
            std::memset(data.texsize, 0, sizeof(data.texsize));
            std::memset(data.spread, 0, sizeof(data.spread));
            if (!fixed) {
                std::memset(data.wvp, 0, sizeof(data.wvp));
                return;  // Light data is outside this upload. Remember prior writes.
            }
            if (lit) std::memset(data.lt, 0, sizeof(data.lt));
            lit = types != 0;
        }

        void Combiner(const State& s) {
            static_assert(kMPsConstant1 == kMPsConstant0 + 8 * 4);
            static_assert(kMPsFinalConstant1 == kMPsFinalConstant0 + 4);
            const auto* pc = s.simple.data() + (kMPsConstant0 >> 2);
            const auto* fc = s.simple.data() + (kMPsFinalConstant0 >> 2);
            if (valid && !std::memcmp(colors, pc, sizeof(colors)) &&
                !std::memcmp(final_colors, fc, sizeof(final_colors))) {
                Color(s.rs[kRsTextureFactor], data.tfactor);
                return;
            }
            FillCombinerConstants(s, data);
            std::memcpy(colors, pc, sizeof(colors));
            std::memcpy(final_colors, fc, sizeof(final_colors));
            valid = true;
        }
    } draw_scratch_;
    struct LastConstants {""")
    text = edit(text, "    DrawConstants c;\n    const size_t cbytes",
                "    DrawConstants& c = draw_scratch_.data;\n    const size_t cbytes")
    text = edit(text, "        std::memset(&c, 0, cbytes);",
                "        draw_scratch_.Begin(sh.fixed_transform, sh.fixed_transform ? sh.fk.types : 0);")
    return edit(text, "        FillCombinerConstants(s, c);", "        draw_scratch_.Combiner(s);")
