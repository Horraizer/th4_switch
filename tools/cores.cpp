// Keep emulated threads on core 1 together for Xbox priority ordering.
// Every caller sets its own mask. Never wait for another thread to migrate.
#include <switch.h>
#include "core/log.h"
#include "host.h"

namespace host { void RegisterDrawThread(int role); }
extern "C" void fnr3_place_thread(int role) {
    if (role == 0 || role == 1) host::RegisterDrawThread(role);
    if (role < 0 || role > 2) return;
    static constexpr struct { s32 core; const char* name; } places[] = {
        {1, "title"}, {2, "render"}, {0, "service"}};
    const auto& place = places[role];
    if (!host::CoreLayout()) {
        s32 core = -1;
        u64 actual = 0;
        if (R_SUCCEEDED(svcGetThreadCoreMask(&core, &actual, CUR_THREAD_HANDLE)))
            LOGR("threads: %s inherited core %d mask %X", place.name, int(core), unsigned(actual));
        return;
    }
    u64 available = 0;
    if (R_FAILED(svcGetInfo(&available, InfoType_CoreMask, CUR_PROCESS_HANDLE, 0)) ||
        (available & 7) != 7) {
        LOGR("threads: %s layout unavailable, process mask %X", place.name, unsigned(available));
        return;
    }
    const u64 mask = 1ULL << place.core;
    const auto rc = svcSetThreadCoreMask(CUR_THREAD_HANDLE, place.core, mask);
    s32 core = -1;
    u64 actual = 0;
    if (R_FAILED(rc) || R_FAILED(svcGetThreadCoreMask(&core, &actual, CUR_THREAD_HANDLE)) ||
        core != place.core || actual != mask) {
        LOGR("threads: %s core %d not confirmed, result %X mask %X", place.name,
             int(place.core), unsigned(rc), unsigned(actual));
    } else {
        LOGR("threads: %s core %d mask %X", place.name, int(core), unsigned(actual));
    }
}
