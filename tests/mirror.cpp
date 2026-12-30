// Exercise the same memory helpers used by the Switch guest. Reserve a
// sparse address range so a missed translation cannot pass by accident.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "kernel/kernel.h"
#include <windows.h>
#include <cstdio>

namespace kernel { uint8_t* g_base = nullptr; }

int main() {
    static_assert(thps_va(0x07FFFFFF) == 0x07FFFFFF);
    static_assert(thps_va(0x0C000000) == 0x0C000000);
    static_assert(thps_va(0xEFFFFFFF) == 0xEFFFFFFF);
    static_assert(thps_va(0xF4000000) == 0xF4000000);
    static_assert(thps_va(0x00010000) == 0x00010000);
    auto* base = static_cast<uint8_t*>(VirtualAlloc(nullptr, 1ull << 32, MEM_RESERVE, PAGE_NOACCESS));
    if (!base) return 1;
    kernel::g_base = base;
    for (uint32_t off : {0u, 0x03fff000u}) {
        if (!VirtualAlloc(base + 0x80000000u + off, 4096, MEM_COMMIT, PAGE_READWRITE)) return 2;
        for (uint32_t index : {off, off + 4092}) {
            X86_MEM32(0x08000000u + index) = 12345;
            if (kernel::R32(0xf0000000u + index) != 12345) return 3;
            kernel::W32(0x80000000u + index, 67890);
            if (X86_MEM32(0x08000000u + index) != 67890) return 4;
            if (X86_PTR(uint8_t, 0xf0000000u + index) != kernel::HostPtr(0x08000000u + index)) return 5;
        }
    }
    X86Context ctx{};
    ctx.eax = 0xA5;
    ctx.edi = 0x08000000;
    ctx.ecx = 32;
    x86_rep_stos(ctx, base, 1);
    ctx.esi = 0xf0000000;
    ctx.ecx = 8;
    x86_rep_movs(ctx, base, 4);
    if (ctx.edi != 0x08000040 || ctx.esi != 0xf0000020 || ctx.ecx) return 6;
    for (unsigned i = 0; i < 64; ++i)
        if (kernel::G<uint8_t>(0x80000000u + i) != 0xA5) return 7;
    VirtualFree(base, 0, MEM_RELEASE);
    std::puts("PASS physical window, both 64 MiB aliases, boundary loads, stores, host pointers and non-overlapping string copies");
}
