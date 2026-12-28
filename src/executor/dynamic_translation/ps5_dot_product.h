// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <array>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <cstring>
#if defined(__x86_64__) || defined(_M_X64)
#include <immintrin.h>
#endif

namespace Executor::Jit::VectorSemantic {




inline bool DotProductDoublePrecision(void* destination, const void* left,
                                     const void* right, std::uint8_t control,
                                     std::size_t width, std::uint32_t& mxcsr) noexcept {
    if (!destination || !left || !right || width != 16) return false;
#if defined(__aarch64__) || defined(__x86_64__) || defined(_M_X64)
    std::array<std::uint64_t, 2> lhs{}, rhs{}, output{};
    std::memcpy(lhs.data(), left, 16);
    std::memcpy(rhs.data(), right, 16);
    std::uint32_t exceptions = 0;
#if defined(__aarch64__)
    std::uint64_t saved_control{}, saved_status{};
    asm volatile("mrs %0, fpcr\n\tmrs %1, fpsr"
                 : "=r"(saved_control), "=r"(saved_status));
    // ARM round encoding: nearest/up/down/zero; x86: nearest/down/up/zero.
    constexpr std::uint64_t round_modes[]{0, 2, 1, 3};
    const std::uint64_t control_bits = round_modes[(mxcsr >> 13) & 3] << 22;
    asm volatile("msr fpcr, %0\n\tmsr fpsr, xzr" :: "r"(control_bits) : "memory");
#else
    const unsigned saved_control = _mm_getcsr();


    _mm_setcsr(0x1f80u | (mxcsr & 0x6000u));
#endif
    const auto is_subnormal = [](std::uint64_t v) {
        return (v & 0x7ff0000000000000ull) == 0 &&
               (v & 0x000fffffffffffffull) != 0;
    };
    const auto input = [&](std::uint64_t v) {
        if (is_subnormal(v)) {
            if (mxcsr & 0x40u) v &= 0x8000000000000000ull;
            else exceptions |= 2u;
        }
        return std::bit_cast<double>(v);
    };
    const auto arithmetic = [&](double a, double b, bool multiply) {
        a = input(std::bit_cast<std::uint64_t>(a));
        b = input(std::bit_cast<std::uint64_t>(b));
        double value{};
#if defined(__aarch64__)
        asm volatile("msr fpsr, xzr" ::: "memory");
        if (multiply) asm volatile("fmul %d0, %d1, %d2" : "=w"(value) : "w"(a), "w"(b));
        else asm volatile("fadd %d0, %d1, %d2" : "=w"(value) : "w"(a), "w"(b));
        std::uint64_t status{};
        asm volatile("mrs %0, fpsr" : "=r"(status) :: "memory");
        const std::uint32_t flags = (status & 1u) | ((status & 2u) << 1) |
            ((status & 4u) << 1) | ((status & 8u) << 1) | ((status & 16u) << 1);
#else
        _mm_setcsr(0x1f80u | (mxcsr & 0x6000u));
        const auto av = _mm_set_sd(a), bv = _mm_set_sd(b);
        value = _mm_cvtsd_f64(multiply ? _mm_mul_sd(av, bv) : _mm_add_sd(av, bv));
        const std::uint32_t flags = _mm_getcsr() & 0x3fu;
#endif
        exceptions |= flags;
        auto bits = std::bit_cast<std::uint64_t>(value);

        const auto is_nan = [](std::uint64_t v) {
            return (v & 0x7fffffffffffffffull) > 0x7ff0000000000000ull;
        };
        if ((flags & 1u) && !is_nan(std::bit_cast<std::uint64_t>(a)) &&
            !is_nan(std::bit_cast<std::uint64_t>(b))) bits = 0xfff8000000000000ull;
        if ((mxcsr & 0x8000u) && is_subnormal(bits)) {
            bits &= 0x8000000000000000ull;
            exceptions |= 0x30u;
        }
        return std::bit_cast<double>(bits);
    };
    std::array<double, 2> products{};
    for (unsigned i = 0; i != 2; ++i) {
        if (control & (0x10u << i))
            products[i] = arithmetic(std::bit_cast<double>(lhs[i]), std::bit_cast<double>(rhs[i]), true);
    }
    const auto sum = std::bit_cast<std::uint64_t>(arithmetic(products[0], products[1], false));
#if defined(__aarch64__)
    asm volatile("msr fpcr, %0\n\tmsr fpsr, %1" :: "r"(saved_control), "r"(saved_status) : "memory");
#else
    _mm_setcsr(saved_control);
#endif
    mxcsr |= exceptions;

    if (exceptions & ~(mxcsr >> 7) & 0x3fu) return false;
    for (unsigned i = 0; i != 2; ++i) if (control & (1u << i)) output[i] = sum;
    std::memcpy(destination, output.data(), 16);
    return true;
#else
    return false;
#endif
}
}
