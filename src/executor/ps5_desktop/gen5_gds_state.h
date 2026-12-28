#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <span>
#include <vector>

namespace Lsx4::Ps5Desktop {



struct Gen5GdsState {
    static constexpr std::size_t Dwords = 0x3000;
    std::array<std::uint32_t, Dwords> words{};




    template <typename Read, typename Write>
    bool TransferDma(const std::uint32_t control, const std::uint32_t command,
                     const std::uint64_t source, const std::uint64_t destination,
                     Read read, Write write) {
        constexpr auto permitted_control = UINT32_C(0xe0300001) |
            (3u << 13u) | (3u << 25u);





        constexpr auto raw_wait = UINT32_C(0x40000000);
        if ((control & ~permitted_control) != 0u ||
            (command & ~(UINT32_C(0x03ffffff) | raw_wait)) != 0u) return false;
        const auto count = static_cast<std::size_t>(command & 0x03ffffffu);
        const auto src = (control >> 29u) & 3u;
        const auto dst = (control >> 20u) & 3u;
        const auto memory = [](const auto selector) { return selector == 0u || selector == 3u; };
        const auto range = [count](const std::uint64_t offset) {
            return offset <= sizeof(words) && count <= sizeof(words) - offset;
        };
        if (count == 0u || count > sizeof(words) ||
            (src != 1u && dst != 1u) ||
            (!memory(src) && src != 1u && src != 2u) ||
            (!memory(dst) && dst != 1u) ||
            (src == 1u && !range(source)) ||
            (dst == 1u && !range(destination)) ||
            (memory(src) && (source == 0u || source > UINT64_MAX - count)) ||
            (memory(dst) && (destination == 0u || destination > UINT64_MAX - count)) ||
            (src == 2u && (source > UINT32_MAX || (destination & 3u) != 0u || (count & 3u) != 0u))) {
            return false;
        }


        std::vector<std::byte> bytes(count);
        if (src == 1u) {
            std::memcpy(bytes.data(), reinterpret_cast<const std::byte*>(words.data()) + source, count);
        } else if (src == 2u) {
            for (std::size_t i = 0; i < count; ++i)
                bytes[i] = static_cast<std::byte>(source >> ((i & 3u) * 8u));
        } else if (!read(source, bytes.data(), count)) {
            return false;
        }
        if (dst == 1u) {
            std::memcpy(reinterpret_cast<std::byte*>(words.data()) + destination, bytes.data(), count);
            return true;
        }
        return write(destination, bytes.data(), count);
    }

    bool PublishRetired(const std::span<const std::byte> output, const bool succeeded) {
        if (!succeeded || output.size() != sizeof(words)) return false;
        std::memcpy(words.data(), output.data(), output.size());
        return true;
    }
};

}
