"""Adjust the 4928 Bink submission before its vertex data enters the UP ring."""

CALL = "    DrawUp(a[0], a[1], HostPtr(a[2]), a[3]);"
MOVIE = """    static_assert(SYM(D3DDevice_DrawVerticesUP) == 0x114050);
    static_assert(!hle::Find("D3DDevice_DrawVerticesUP").mapped);
    // The sole Bink strip call returns to 0x29DB5. DrawUp copies its input
    // into the ring synchronously. No movie state survives this draw.
    if (R32(ctx.esp) == 0x29DB5u && g_state.vs_handle == 0x144 &&
        a[0] == 6 && a[1] == 4 && a[3] == sizeof(thps::MovieVertex)) [[unlikely]] {
        thps::MovieQuad quad;
        if (thps::FitMovie(quad, HostPtr(a[2]), app::Widescreen())) {
            DrawUp(6, 4, quad.data(), sizeof(thps::MovieVertex));
            return 0;
        }
    }
"""


def runtime(path, text, edit):
    if path != "xdk/d3d8.cpp":
        return text
    anchor = "HLE_STDCALL(D3DDevice_DrawVerticesUP, 4)"
    if text.count(CALL) != 1 or CALL not in text[text.index(anchor):].split("\n}", 1)[0]:
        raise ValueError("Review movie draw site")
    text = edit(text, '#include "xdk/hle.h"', '#include "xdk/hle.h"\n#include "gpu/movie18.h"')
    return edit(text, CALL, MOVIE + CALL)
