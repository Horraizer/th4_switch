#pragma once
#include "equal13.h"
#include <atomic>
#include <cstdint>
#include <cstring>
#include <memory>
#include <new>
#ifndef __SWITCH__
#include <cstdlib>
#include <vector>
#endif

namespace thps {
// The producer appends only. Each queued batch sees a frozen prefix. A new
// generation can start only after the last batch reading the old one is done.
inline constexpr uint32_t kGeometryBytes = 4u << 20;
inline constexpr uint32_t kSavedSpan = 1u << 31;  // span sizes are at most 1 MiB
inline bool static_geometry = true;

struct GeometryView {
    const uint8_t* data = nullptr;
    uint32_t size = 0;
    uint64_t generation = 0;
};

inline thread_local GeometryView replay_geometry;

struct GeometryBatch {
    GeometryView view{};
#ifndef __SWITCH__
    // The host verifier takes an independent snapshot at draw time and
    // checks every queued span at replay, after the title has moved on.
    std::vector<uint8_t> expected;
    mutable size_t checked = 0;
    void Remember(const void* src, uint32_t size) {
        static const bool audit = std::getenv("THPS_VERIFY_STATIC") != nullptr;
        if (!audit) return;
        const auto* p = static_cast<const uint8_t*>(src);
        expected.insert(expected.end(), p, p + size);
    }
#endif
    const uint8_t* Resolve(uint32_t at, uint32_t size) const {
#ifndef __SWITCH__
        if (at > view.size || size > view.size - at) std::abort();
        if (!expected.empty()) {
            if (size > expected.size() - checked ||
                std::memcmp(expected.data() + checked, view.data + at, size)) std::abort();
            checked += size;
        }
#endif
        return view.data + at;
    }
    void Clear() {
        view = {};
#ifndef __SWITCH__
        if (checked != expected.size()) std::abort();
        expected.clear();
        checked = 0;
#endif
    }
};

class GeometryStore {
    struct Entry { uint32_t from, size, at; uint16_t lo, hi; };
    static constexpr uint32_t kBuckets = 8192;
    struct Storage {
        Entry slots[kBuckets][2];
        alignas(64) uint8_t bytes[kGeometryBytes];
    };
    std::unique_ptr<Storage> store_;
    uint32_t end_ = 0;
    uint64_t generation_ = 0, last_ = 0;
    bool full_ = false;
    inline static std::atomic<uint64_t> serial_{0};

    void Reset() {
        std::memset(store_->slots, 0, sizeof(store_->slots));
        generation_ = ++serial_;
        end_ = 0;
        full_ = false;
    }

public:
    uint64_t reused = 0, filled = 0, index_reused = 0;
    void Enable() {
        if (store_) return;
        store_.reset(new (std::nothrow) Storage);
        if (store_) Reset();
    }
    void Retire(uint64_t completed) {
        if (full_ && completed >= last_) Reset();
    }

    bool Capture(GeometryBatch& out, uint64_t batch, uint32_t from, uint32_t size,
                 const void* src, uint32_t& at, uint16_t* lo = nullptr, uint16_t* hi = nullptr) {
        const bool indices = lo && hi;
        if (!store_ || full_ || size < (indices ? 32u : 128u) || size > 65536 ||
            (indices && (size & 1u))) return false;
        const uint32_t key = indices ? size | kSavedSpan : size;
        auto& bucket = store_->slots[((from ^ (key * 31u)) * 2654435761u) >> 19];
        Entry* slot = &bucket[0];
        if (slot->size && (slot->from != from || slot->size != key)) slot = &bucket[1];
        if (slot->size) {
            // Guest addresses can be recycled or edited without a lock.
            // A changed range uses the original batch path for this draw.
            if (slot->from != from || slot->size != key ||
                !SnapshotEqual(store_->bytes + slot->at, src, size)) return false;
            if (indices) index_reused += size;
            else reused += size;
        } else {
            const uint32_t padded = (size + 15) & ~15u;
            if (padded > kGeometryBytes - end_) {
                full_ = true;
                return false;
            }
            *slot = {from, key, end_, 65535, 0};
            std::memcpy(store_->bytes + end_, src, size);
            // Limits belong to this exact immutable index snapshot.
            if (indices) {
                for (uint32_t i = 0; i < size; i += 2) {
                    uint16_t v;
                    std::memcpy(&v, store_->bytes + end_ + i, 2);
                    if (v < slot->lo) slot->lo = v;
                    if (v > slot->hi) slot->hi = v;
                }
            }
            if (padded != size) std::memset(store_->bytes + end_ + size, 0, padded - size);
            end_ += padded;
            filled += size;
        }
        if (indices) {
            *lo = slot->lo;
            *hi = slot->hi;
        }
        last_ = batch;
        at = slot->at;
        out.view = {store_->bytes, end_, generation_};
#ifndef __SWITCH__
        out.Remember(src, size);
#endif
        return true;
    }
};

// One mirror per physical deko work slot. The normal upload ring may use
// the whole slot until the first successful bind reserves its tail. Only
// append there until the slot fence has completed, even on partial submits.
struct GeometryMirror {
    uint64_t generation = 0;
    uint32_t valid = 0, flushed = 0;
    bool bound = false;

    void Begin(uint32_t slice, uint32_t previous_usage) {
        if (slice < kGeometryBytes || previous_usage > slice - kGeometryBytes)
            valid = flushed = 0;
        bound = false;
    }
    uint32_t Limit(uint32_t slice) const { return bound ? slice - kGeometryBytes : slice; }

    bool Bind(const GeometryView& view, const void* src, uint32_t bytes,
              uint8_t* slot, uint32_t slice, uint32_t used, uint32_t budget, uint32_t& offset) {
        if (!view.data || !src || bytes < 4 || view.size > kGeometryBytes) return false;
        const uintptr_t pos = uintptr_t(src) - uintptr_t(view.data);
        if (pos >= view.size || bytes > view.size - pos || (pos & 15u)) return false;
        if (!bound) {
            // Keep room for this entire draw. If a large upload already used
            // the tail, it owns that space until the next fence.
            if (uint64_t(used) + budget + kGeometryBytes > slice) return false;
            bound = true;
            if (generation != view.generation) {
                generation = view.generation;
                valid = flushed = 0;
            }
        }
        if (generation != view.generation) return false;
        const uint32_t base = slice - kGeometryBytes;
        if (valid < view.size) {
            std::memcpy(slot + base + valid, view.data + valid, view.size - valid);
            valid = view.size;
        }
        offset = base + uint32_t(pos);
        return true;
    }
};
}  // namespace thps
