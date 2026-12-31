#pragma once
#include "gpu/equal13.h"

#include <cstdint>
#include <cstring>

namespace thps {

// Only ask for the resource epoch when the global write serial has advanced.
// Sampled/whole signatures still cover writes made without a lock across frames.
struct GuestWrites {
    uint64_t seen = 0, epoch = 0;

    template<class Lookup>
    bool Changed(uint64_t serial, Lookup lookup) {
        if (seen == serial) return false;
        const uint64_t now = lookup();
        seen = serial;
        const bool changed = epoch != now;
        epoch = now;
        return changed;
    }
};

template<class Tex, class Lookup, class Sample, class Full>
bool NeedsUpload(Tex& t, bool same, uint64_t frame, uint64_t palette, uint64_t serial,
                 uint32_t every, uint64_t key, Lookup lookup, Sample sample, Full full) {
    const bool written = t.writes.Changed(serial, lookup);
    if (same && !written && t.frame == frame + 1 && t.palette == palette) return false;
    t.frame = frame + 1;
    const bool palette_changed = palette != t.palette;
    t.palette = palette;
    if (every > 1) {
        const uint64_t sampled = sample() ^ t.writes.epoch ^ palette;
        if (same && !written && !palette_changed && (frame + (key >> 6)) % every && sampled == t.sampled)
            return false;
        t.sampled = sampled;
    }
    const uint64_t sig = full(t.writes.epoch) ^ palette;
    if (same && t.sig == sig) return false;
    t.sig = sig;
    return true;
}

// This cache covers shaders and immutable pipeline state. Vertex addresses
// are still bound per draw. Dynamic state has a separate validity flag.
template<class Assembly>
struct DrawBindings {
    uint64_t generation = 0;
    const void* vertex = nullptr;
    const void* pixel = nullptr;
    decltype(Assembly::elements) elements{};
    decltype(Assembly::topology) topology{};
    uint32_t count = 0, regs = 0, strides[16]{};

    void Reset() { generation = 0; }

    bool Reuse(uint64_t gen, const void* vs, const void* ps, const Assembly& a) {
        if (!gen) {
            Reset();
            return false;
        }
        if (gen == generation && vs == vertex && ps == pixel && topology == a.topology &&
            count == a.buffer_count && regs == a.regs && !std::memcmp(&elements, &a.elements, sizeof(elements))) {
            uint32_t i = 0;
            while (i < count && strides[i] == a.buffers[i].stride) ++i;
            if (i == count) return true;
        }
        generation = gen;
        vertex = vs;
        pixel = ps;
        topology = a.topology;
        count = a.buffer_count;
        regs = a.regs;
        elements = a.elements;
        for (uint32_t i = 0; i < count; ++i) strides[i] = a.buffers[i].stride;
        return false;
    }
};

}  // namespace thps
