#pragma once
#include "cpu/x86_ops.h"

// The kernel allocates thread stacks in 0xD0000000..0xDFFFFFFF.
// thps_va is identity throughout that range and the next 16 bytes.
// For any other stack, translate each word (including mirror crossings).
namespace thps::stack {
template<unsigned N>
inline bool Contiguous(uint32_t first) {
    static_assert(N == 3 || N == 4);
    return (first >> 28) == 0xdu;
}

template<unsigned N>
[[gnu::cold, gnu::noinline]] inline void SplitPush(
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
    std::memcpy(base + low, words, 4 * N);
}

template<unsigned N>
struct Words { uint32_t data[N]; };

template<unsigned N>
[[gnu::cold, gnu::noinline]] inline Words<N> SplitPop(X86Context& ctx, uint8_t* base) {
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
    std::memcpy(words.data, base + ctx.esp, sizeof(words.data));
    ctx.esp += sizeof(words.data);
    return words;
}
}  // namespace thps::stack
