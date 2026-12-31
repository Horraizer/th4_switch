#pragma once
#include "cpu/x86_ops.h"

// Keep the original guest addresses and word order. Only a range inside a
// single 64 MiB window can be translated as one pointer (see thps_va).
namespace thps::stack {
template<unsigned N>
inline bool Contiguous(uint32_t first) {
    static_assert(N == 3 || N == 4);
    return (first & 0x03ffffffu) <= 0x04000000u - 4 * N;
}

template<unsigned N>
[[gnu::cold, gnu::noinline]] static void SplitPush(
    X86Context& ctx, uint8_t* base, uint32_t a, uint32_t b, uint32_t c, uint32_t d) {
    if constexpr (N == 4) X86_PUSH32(d);
    X86_PUSH32(c);
    X86_PUSH32(b);
    X86_PUSH32(a);
}

// The first argument is the return address, at the lowest guest address.
template<unsigned N>
static inline void Push(X86Context& ctx, uint8_t* base,
                        uint32_t a, uint32_t b, uint32_t c, uint32_t d = 0) {
    const uint32_t low = ctx.esp - 4 * N;
    if (!Contiguous<N>(low)) [[unlikely]] {
        SplitPush<N>(ctx, base, a, b, c, d);
        return;
    }
    const uint32_t words[] = {a, b, c, d};
    ctx.esp = low;
    std::memcpy(base + thps_va(low), words, 4 * N);
}

template<unsigned N>
struct Words { uint32_t data[N]; };

template<unsigned N>
[[gnu::cold, gnu::noinline]] static Words<N> SplitPop(X86Context& ctx, uint8_t* base) {
    Words<N> words;
    for (auto& w : words.data) {
        w = X86_MEM32(ctx.esp);
        ctx.esp += 4;
    }
    return words;
}

template<unsigned N>
static inline Words<N> Pop(X86Context& ctx, uint8_t* base) {
    if (!Contiguous<N>(ctx.esp)) [[unlikely]] return SplitPop<N>(ctx, base);
    Words<N> words;
    std::memcpy(words.data, base + thps_va(ctx.esp), sizeof(words.data));
    ctx.esp += sizeof(words.data);
    return words;
}
}  // namespace thps::stack
