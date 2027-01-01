#pragma once

#include "cpu/x86_ops.h"

// Only the Switch guest object library includes this header. ELF weak
// aliases give the normal entry and its implementation one address. An
// override in another translation unit still wins for the public symbol,
// while explicit __imp__ calls still enter the original implementation.
// Traced functions need their prologue and epilogue. Leave them intact.
#if defined(__SWITCH__) && defined(__ELF__) && defined(__GNUC__) && !defined(THPS_REFERENCE_WEAK21)
#undef X86_WEAK_FUNC
#define X86_WEAK_FUNC(name, impl) \
    extern "C" __typeof__(impl) name __attribute__((weak, alias(#impl)));
#endif
