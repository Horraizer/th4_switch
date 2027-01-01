// Run the generated Switch poll and FPS drawing code with simulated HID
// and the actual ImGui draw lists. Stop before the deko3d upload.
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <mutex>
#include <imgui.h>
#include "fps_toggle.h"

using u32 = uint32_t;
using u64 = uint64_t;
enum : u64 {
    HidNpadButton_A=1, HidNpadButton_B=2, HidNpadButton_X=4, HidNpadButton_Y=8,
    HidNpadButton_StickL=16, HidNpadButton_StickR=32, HidNpadButton_L=64, HidNpadButton_R=128,
    HidNpadButton_ZL=256, HidNpadButton_ZR=512, HidNpadButton_Plus=1024, HidNpadButton_Minus=2048,
    HidNpadButton_Left=4096, HidNpadButton_Up=8192, HidNpadButton_Right=16384, HidNpadButton_Down=32768,
    HidNpadButton_LeftSL=1u<<24, HidNpadButton_LeftSR=1u<<25,
    HidNpadButton_RightSL=1u<<26, HidNpadButton_RightSR=1u<<27
};
enum : u32 {
    HidNpadStyleTag_NpadFullKey=1, HidNpadStyleTag_NpadHandheld=2, HidNpadStyleTag_NpadJoyDual=4,
    HidNpadStyleTag_NpadJoyLeft=8, HidNpadStyleTag_NpadJoyRight=16
};
struct PadState {
    u64 buttons = 0;
    u32 style = HidNpadStyleTag_NpadFullKey;
    bool connected = true;
    int polls = 0;
};
struct HidAnalogStickState { int x, y; };
void padUpdate(PadState* s) { ++s->polls; }
bool padIsConnected(PadState* s) { return s->connected; }
u64 padGetButtons(PadState* s) { return s->buttons; }
u32 padGetStyleSet(PadState* s) { return s->style; }
HidAnalogStickState padGetStickPos(PadState*, int i) { return {i+10, i+20}; }

namespace host {
static unsigned reports;
static bool last_rt;
void ProfileRT(bool down) { ++reports; last_rt = down; }
}
bool g_show_fps = false;
#include <fps_ui.inc>
namespace app {
struct {
    void (*pad)(int, input::Pad&) = nullptr;
    void (*ui)(double) = &host::FpsUi;
} kGame;
std::mutex lock;
std::mutex& UiLock() { return lock; }
}
namespace input {
std::mutex g_lock;
PadState g_pads[4];
int g_single[4];
bool g_stopped, g_screen_open, g_seen[4];
int64_t g_seen_ms[4];
int64_t NowMs() { return 10; }
#include <fps_pad.inc>
}
struct DekoBackend {
    bool ui_ = true;
    int swap_w_ = 1280, swap_h_ = 720;
    double fps_ = 59.8;
    int draws = 0;
    void DrawUi(int);
};
#include <fps_draw.inc>

int main() {
    InitUi();
    unsigned char* pixels = nullptr;
    int w, h;
    ImGui::GetIO().Fonts->GetTexDataAsRGBA32(&pixels, &w, &h);
    assert(pixels && w && h);
    DekoBackend backend;
    auto check = [&](bool visible) {
        const int frames = ImGui::GetFrameCount(), draws = backend.draws;
        backend.DrawUi(0);
        assert(host::ShowFps() == visible);
        assert(ImGui::GetFrameCount() == frames + int(visible));
        assert(backend.draws == draws + int(visible));
    };
    auto& history = thps::frame_history;
    assert(!history.Latest() && !history.Peak());
    history.Push(33333333);
    for (int i = 0; i < 59; ++i) history.Push(16666667);
    assert(history.At(0) == 33333333 && history.Peak() == 33333333 && history.Latest() == 16666667);
    history.Push(20000000);
    assert(history.Peak() == 20000000 && history.Latest() == 20000000);
    auto poll = [](u64 buttons, int port = 0) {
        auto& pad = input::g_pads[port];
        int before = pad.polls;
        pad.buttons = buttons;
        auto result = input::Poll(port);
        assert(pad.polls == before + 1);
        return result;
    };
    constexpr auto left = HidNpadButton_StickL, right = HidNpadButton_StickR;
    auto& first = input::g_pads[0];
    assert(poll(HidNpadButton_ZR, 1).analog[7] == 255 && host::reports == 0);
    assert(poll(HidNpadButton_ZL).analog[6] == 255 && !host::last_rt);
    assert(poll(HidNpadButton_ZR).analog[7] == 255 && host::last_rt);
    poll(0);
    assert(host::reports == 3 && !host::last_rt);
    for (bool initial : {false, true}) {
        g_show_fps = initial;
        for (auto style : {HidNpadStyleTag_NpadFullKey, HidNpadStyleTag_NpadHandheld, HidNpadStyleTag_NpadJoyDual}) {
            first.style = style;
            check(initial);
            assert(poll(left).buttons == 64);
            assert(poll(right).buttons == 128);
            assert(poll(left | right, 1).buttons == 192);
            check(initial);
            for (int n = 0; n < 50; ++n) {
                auto p = poll(left | right | HidNpadButton_B | HidNpadButton_Plus);
                assert(p.buttons == 16 && p.analog[0] == 255);
                assert(p.lx == 10 && p.ly == 20 && p.rx == 11 && p.ry == 21);
                assert(host::ShowFps() != initial);
            }
            check(!initial);
            first.connected = false;
            poll(0);
            first.connected = true;
            assert(!poll(left | right).buttons);
            assert(!poll(right).buttons);
            assert(!poll(left | right).buttons);
            assert(!poll(left).buttons);
            check(!initial);
            poll(0);
            assert(!poll(left | right).buttons);
            for (int n = 0; n < 12; ++n) {
                assert(!poll(left | right).buttons);
                assert(thps::fps_toggle.Display(initial) == thps::FpsToggle::Timing);
            }
            for (int height : {720, 1080}) {
                backend.swap_w_ = height * 16 / 9;
                backend.swap_h_ = height;
                history.Push(33333333);
                history.Push(16666667);
                backend.fps_ = 0; // No one-second average yet.
                check(true);
                backend.fps_ = 59.8;
                check(true);
                const ImDrawData* dd = ImGui::GetDrawData();
                assert(dd && dd->TotalVtxCount > 4 * 60);
                bool slow = false, normal = false, late = false;
                for (int i = 0; i < dd->CmdListsCount; ++i)
                    for (const auto& v : dd->CmdLists[i]->VtxBuffer) {
                        assert(v.pos.x >= 0 && v.pos.x < backend.swap_w_ &&
                               v.pos.y >= 0 && v.pos.y < height / 10);
                        normal |= v.col == IM_COL32(108,230,185,255);
                        slow |= v.col == IM_COL32(255,91,83,255);
                        late |= v.col == IM_COL32(255,196,69,255);
                    }
                assert(slow && normal && late);
            }
            poll(0);
            assert(!poll(left | right).buttons);
            check(initial);
            poll(0);
            assert(g_show_fps == initial);
        }
    }
    first.style = HidNpadStyleTag_NpadJoyLeft;
    assert(poll(left).buttons == 32);
    first.style = HidNpadStyleTag_NpadJoyRight;
    assert(poll(right).buttons == 32);
    check(true);
    ImGui::DestroyContext();
    std::puts("PASS L3+R3 input, hold, release, reconnect, three modes, 60 gaps, 720/1080 UI and both defaults");
}
