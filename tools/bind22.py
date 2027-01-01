"""Load the sampler filtering setting once per draw and inline memo hits."""
ARGS = "const State& s, int i, const DrawTextures& stages, bool clamp, uint64_t gen"
DECL = "    uint32_t StageSampler(" + ARGS
DEF = "uint32_t DekoBackend::StageSampler(" + ARGS
LOOP = "    for (int i = 0; i < 4; i++) tex[i] = dkMakeTextureHandle(stages.view[i], StageSampler(s, i, stages, clamp, pgen));"
OPS = (
    (DECL + ");", DECL + ", uint32_t aniso = app::Get().aniso);"),
    (DEF + ") {", "[[gnu::always_inline]] inline " + DEF + ", uint32_t aniso) {"),
    ("func = s.rs[kRsShadowFunc], aniso = app::Get().aniso;", "func = s.rs[kRsShadowFunc];"),
    (LOOP, """    const uint32_t draw_aniso = app::Get().aniso;
    for (int i = 0; i < 4; i++)
        tex[i] = dkMakeTextureHandle(stages.view[i], StageSampler(s, i, stages, clamp, pgen, draw_aniso));"""),
)


def deko(text, edit, reverse=False):
    applied = OPS[0][1] in text
    for a, b in OPS:
        if (text.count(a), text.count(b)) != (int(not applied), int(applied)):
            raise ValueError("Recheck sampler order and inputs")
    if applied == reverse:
        for a, b in OPS:
            text = edit(text, b, a) if reverse else edit(text, a, b)
    return text
