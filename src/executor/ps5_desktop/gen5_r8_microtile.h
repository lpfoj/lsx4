// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <cstring>
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <atomic>
#endif

namespace Lsx4::Ps5Desktop {

#if defined(LSX4_PS5_DESKTOP_PATH)

inline std::atomic<std::uint64_t> g_gen5_r8_microtile_to_linear_admitted_images{};
inline std::atomic<std::uint64_t> g_gen5_r8_microtile_to_tiled_admitted_images{};
#endif




inline bool Gen5R8MicrotileEquationProven(
        const std::array<std::uint32_t,16>& x_masks,
        const std::array<std::uint32_t,16>& y_masks,
        std::uint32_t address_bits, std::uint32_t block_bytes,
        std::uint32_t width_bits, std::uint32_t height_bits,
        std::uint32_t slice_term) {
    if constexpr (std::endian::native != std::endian::little) return false;
    if (address_bits != 16u || block_bytes != 65536u || width_bits != 8u ||
            height_bits != 8u || slice_term >= block_bytes || (slice_term & 15u)) return false;
    constexpr std::array<std::uint32_t,4> low_x{1u,0u,2u,0u};
    constexpr std::array<std::uint32_t,4> low_y{0u,1u,0u,2u};
    for (unsigned bit=0;bit<4u;++bit)
        if (x_masks[bit]!=low_x[bit] || y_masks[bit]!=low_y[bit]) return false;
    for (unsigned bit=4u;bit<16u;++bit)
        if (((x_masks[bit]|y_masks[bit]) & 3u) != 0u) return false;
    return true;
}

inline bool Gen5R8MicrotileSpansDisjoint(const void* source, std::size_t source_bytes,
        const void* destination, std::size_t destination_bytes) {
    const auto src=reinterpret_cast<std::uintptr_t>(source);
    const auto dst=reinterpret_cast<std::uintptr_t>(destination);
    if (!source || !destination || src>UINTPTR_MAX-source_bytes ||
            dst>UINTPTR_MAX-destination_bytes) return false;
    return src+source_bytes<=dst || dst+destination_bytes<=src;
}




inline std::uint32_t Gen5R8MappedLoad4(const std::uint8_t* source) {
#if defined(__aarch64__)
    std::uint32_t value;
    asm volatile("ldr %w0, [%1]" : "=r"(value) : "r"(source) : "memory");
    return value;
#else
    std::uint32_t value;
    std::memcpy(&value,source,4u);
    return value;
#endif
}
inline void Gen5R8MappedStore4(std::uint8_t* destination, std::uint32_t value) {
#if defined(__aarch64__)
    asm volatile("str %w1, [%0]" : : "r"(destination), "r"(value) : "memory");
#else
    std::memcpy(destination,&value,4u);
#endif
}




inline void Gen5R8MicrotileToLinear(const std::uint8_t* cpu_source,
        std::uint8_t* linear_destination, std::size_t stride) {
    std::array<std::uint32_t,4> tile;
    std::memcpy(tile.data(),cpu_source,16u);
    const std::uint32_t r0=(tile[0]&0xffffu)|(tile[1]<<16u);
    const std::uint32_t r1=(tile[0]>>16u)|(tile[1]&0xffff0000u);
    const std::uint32_t r2=(tile[2]&0xffffu)|(tile[3]<<16u);
    const std::uint32_t r3=(tile[2]>>16u)|(tile[3]&0xffff0000u);
    Gen5R8MappedStore4(linear_destination,r0);
    Gen5R8MappedStore4(linear_destination+stride,r1);
    Gen5R8MappedStore4(linear_destination+2u*stride,r2);
    Gen5R8MappedStore4(linear_destination+3u*stride,r3);
}




inline void Gen5R8MicrotileToTiled(const std::uint8_t* linear_source,
        std::uint8_t* cpu_destination, std::size_t stride) {
    const auto r0=Gen5R8MappedLoad4(linear_source);
    const auto r1=Gen5R8MappedLoad4(linear_source+stride);
    const auto r2=Gen5R8MappedLoad4(linear_source+2u*stride);
    const auto r3=Gen5R8MappedLoad4(linear_source+3u*stride);
    const std::array<std::uint32_t,4> tile{
        (r0&0xffffu)|(r1<<16u),(r0>>16u)|(r1&0xffff0000u),
        (r2&0xffffu)|(r3<<16u),(r2>>16u)|(r3&0xffff0000u)};
    std::memcpy(cpu_destination,tile.data(),16u);
}

}
