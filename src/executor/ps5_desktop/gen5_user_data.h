#pragma once

#include <array>
#include <cstdint>
#include <span>

namespace Lsx4::Ps5Desktop {



using Gen5GraphicsUserData = std::array<std::uint32_t, 32>;

constexpr std::uint32_t Gen5GraphicsUserDataCount(std::uint32_t rsrc2) {
    return ((rsrc2 >> 1u) & 0x1fu) | (((rsrc2 >> 27u) & 1u) << 5u);
}




inline std::span<const std::uint32_t> Gen5DeclaredUserData(
    std::span<const std::uint32_t> bank, std::uint32_t count) {
    return count <= bank.size() ? bank.first(count) : std::span<const std::uint32_t>{};
}

template <typename RegisterReader>
Gen5GraphicsUserData CaptureGen5GraphicsUserData(
    std::uint32_t register_base, RegisterReader&& read_register) {
    Gen5GraphicsUserData result{};
    for (std::uint32_t word = 0; word < result.size(); ++word) {
        result[word] = read_register(register_base + word);
    }
    return result;
}

}
