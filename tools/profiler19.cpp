// Optional THPS4 CPU sampler. Uses the FNR3 profiler's libnx sampling
// approach. Record only the two draw threads and never follow stack pointers.
// The guest is compiled without frame pointers. No allocation in normal play.
#include <switch.h>
#include "app/app.h"
#include "core/log.h"
#include "host.h"
#include <atomic>
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <string>
#include <unistd.h>

extern "C" void _start(void);

namespace {
struct Sample {
    uint32_t ms, role, pc, lr;
};
struct Header {
    char magic[8];
    uint8_t id[20];
    uint32_t layout;
};
static_assert(sizeof(Header) == 32 && sizeof(Sample) == 16);

std::atomic<Handle> slots[2]{};
Thread worker;
std::atomic<bool> stopping{false};
bool started = false;
std::atomic<bool> record_input{false}, pressed{false};

uint32_t Offset(uint64_t pc, uintptr_t base, uint32_t size) {
    return pc >= base && pc - base < size ? uint32_t(pc - base) : UINT32_MAX;
}

// Do not log, allocate, acquire locks or touch game data while suspended.
bool Read(Handle handle, ThreadContext& ctx) {
    if (R_FAILED(svcSetThreadActivity(handle, ThreadActivity_Paused))) return false;
    Result result = svcGetThreadContext3(&ctx, handle);
    Result resumed = svcSetThreadActivity(handle, ThreadActivity_Runnable);
    if (R_FAILED(resumed)) {
        // Retry before touching any lock the suspended thread could own.
        if (R_FAILED(svcSetThreadActivity(handle, ThreadActivity_Runnable))) {
            stopping.store(true);
            return false;
        }
    }
    return R_SUCCEEDED(result);
}

bool Output(int fd, const void* src, size_t bytes) {
    const auto* p = static_cast<const uint8_t*>(src);
    while (bytes) {
        auto n = ::write(fd, p, bytes);
        if (n <= 0) return false;
        p += n;
        bytes -= n;
    }
    return true;
}

void Capture(void*) {
    const auto base = reinterpret_cast<uintptr_t>(&_start);
    const auto* nro = reinterpret_cast<const uint8_t*>(base);
    Header header{"TH4CPU1", {}, uint32_t(host::CoreLayout())};
    uint32_t textSize;
    std::memcpy(&textSize, nro + 0x24, 4);
    std::memcpy(header.id, nro + 0x40, sizeof(header.id));
    if (std::memcmp(nro + 0x10, "NRO0", 4) || !textSize) {
        LOGR("cpu19: missing NRO header");
        return;
    }
    const auto dir = app::ExeDir() / "logs";
    int fd = -1;
    char name[32];
    for (unsigned i = 0; i < 100; ++i) {
        std::snprintf(name, sizeof(name), "cpu-%02u.bin", i);
        fd = ::open((dir / name).string().c_str(), O_CREAT | O_EXCL | O_WRONLY, 0666);
        if (fd >= 0) break;
        if (errno != EEXIST) break;
    }
    if (fd < 0) {
        LOGR("cpu19: cannot create capture in logs");
        return;
    }
    bool ok = Output(fd, &header, sizeof(header));
    unsigned misses[2]{}, total[2]{}, count = 0;
    Sample samples[256];
    const uint64_t start = armGetSystemTick(), freq = armGetSystemTickFreq();
    LOGR("cpu19: %s start, millisecond samples, limit 300 seconds", name);
    record_input.store(ok);
    auto emit = [&](Sample sample) {
        samples[count++] = sample;
        if (count == 256) {
            ok = Output(fd, samples, sizeof(samples));
            count = 0;
        }
    };
    while (ok && !stopping.load()) {
        svcSleepThread(1000000);
        const uint64_t elapsed = armGetSystemTick() - start;
        if (elapsed >= freq * 300) break;
        const auto ms = uint32_t(elapsed * 1000 / freq);
        if (pressed.exchange(false)) emit({ms, 2, 0, 0});
        for (uint32_t role = 0; ok && role < 2; role++) {
            auto handle = slots[role].load();
            if (!handle) continue;
            ThreadContext ctx;
            if (!Read(handle, ctx)) {
                ++misses[role];
                if (stopping.load()) break;
                continue;
            }
            emit({ms, role, Offset(ctx.pc.x, base, textSize), Offset(ctx.lr, base, textSize)});
            ++total[role];
        }
    }
    record_input.store(false);
    if (ok && count) ok = Output(fd, samples, sizeof(Sample) * count);
    if (::close(fd) != 0) ok = false;
    LOGR("cpu19: %s %s title %u render %u failed %u/%u", name,
         ok && total[0] && total[1] ? "saved" : "incomplete", total[0], total[1], misses[0], misses[1]);
}
}  // namespace

namespace host {
// Serialized by input::Poll's pad lock. Only the player-one RT edge.
void ProfileRT(bool down) {
    if (!record_input.load(std::memory_order_relaxed)) return;
    static bool held;
    if (down && !held) pressed.store(true);
    held = down;
}

void RegisterDrawThread(int role) {
    if (role == 0 || role == 1) slots[role].store(threadGetCurHandle());
}

void StartProfiler() {
    if (R_FAILED(threadCreate(&worker, Capture, nullptr, nullptr, 0x10000, 0x2A, -2))) {
        LOGR("cpu19: thread creation failed");
        return;
    }
    if (R_FAILED(threadStart(&worker))) {
        threadClose(&worker);
        LOGR("cpu19: thread start failed");
        return;
    }
    started = true;
}

void StopProfiler() {
    if (!started) return;
    stopping.store(true);
    threadWaitForExit(&worker);
    threadClose(&worker);
    started = false;
}
}  // namespace host
