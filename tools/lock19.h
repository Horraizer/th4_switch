#pragma once
#include <mutex>

#if (defined(__SWITCH__) || defined(THPS_TEST_LOCK19)) && !defined(THPS_REFERENCE_LOCK19)
#include <atomic>
#include <condition_variable>
#include <cstdint>
#include <exception>

namespace d3d {
class DeviceLock19 {
    // 0 free, 1 reserved for a waiter. A set low bit means
    // unlock must hand off through gate_. Only the owner touches extra_.
    static constexpr uintptr_t queued = 1;
    std::atomic<uintptr_t> owner_{0};
    unsigned extra_ = 0;
    std::mutex gate_;
    std::condition_variable ready_;
    unsigned waiting_ = 0;  // protected by gate_
    static_assert(std::atomic<uintptr_t>::is_always_lock_free);

    static uintptr_t self() noexcept {
#ifdef __SWITCH__
        // Horizon per-thread TLS base, as in the FNR D3D lock.
        uintptr_t id;
        __asm__("mrs %0, tpidrro_el0" : "=r"(id));
#else
        alignas(2) static thread_local unsigned char token;
        uintptr_t id = reinterpret_cast<uintptr_t>(&token);
#endif
        if (!id || (id & queued)) std::terminate();
        return id;
    }

    bool take(uintptr_t me) noexcept {
        uintptr_t v = owner_.load(std::memory_order_relaxed);
        if ((v & ~queued) == me) {
            if (++extra_ == 0) std::terminate();
            return true;
        }
        return v == 0 && owner_.compare_exchange_strong(
            v, me, std::memory_order_acquire, std::memory_order_relaxed);
    }

    [[gnu::noinline]] void park(uintptr_t me) noexcept {
        std::unique_lock guard(gate_);
        uintptr_t v = owner_.load(std::memory_order_relaxed);
        for (;;) {
            // If the owner released before registration, retry without sleeping.
            if (!v) {
                if (owner_.compare_exchange_strong(v, me, std::memory_order_acquire,
                                                    std::memory_order_relaxed)) return;
                continue;
            }
            if (!(v & queued) && !owner_.compare_exchange_strong(
                    v, v | queued, std::memory_order_relaxed)) continue;
            // Setting the tag and entering wait are serialized against handoff.
            // Only a thread holding gate_ can claim the reserved token.
            ++waiting_;
            ready_.wait(guard, [&] {
                return owner_.load(std::memory_order_acquire) == queued;
            });
            owner_.store(me | uintptr_t(--waiting_ != 0), std::memory_order_relaxed);
            return;
        }
    }

    [[gnu::noinline]] void handoff() noexcept {
        std::lock_guard guard(gate_);
        owner_.store(queued, std::memory_order_release);
        ready_.notify_one();
    }

public:
    void lock() noexcept {
        const uintptr_t me = self();
        if (!take(me)) park(me);
    }
    bool try_lock() noexcept { return take(self()); }
    void unlock() noexcept {
        uintptr_t me = self();
        if ((owner_.load(std::memory_order_relaxed) & ~queued) != me) std::terminate();
        if (extra_) {
            --extra_;
            return;
        }
        if (!owner_.compare_exchange_strong(me, 0, std::memory_order_release,
                                            std::memory_order_relaxed)) handoff();
    }
#ifdef THPS_TEST_LOCK19
    unsigned waiters19() {
        std::lock_guard guard(gate_);
        return waiting_;
    }
#endif
};
}  // namespace d3d
#else
namespace d3d { using DeviceLock19 = std::recursive_mutex; }
#endif
