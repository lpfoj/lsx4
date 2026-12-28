// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <array>
#include <cstdint>
#include <string_view>

namespace Lsx4::Ps5Desktop {




template <class Arguments, class Write>
bool TryNpOfflineIdentity(std::string_view symbol, const Arguments& args,
                          std::uint64_t& result, Write&& write) {
    const bool account = symbol == "rbknaUjpqWo";
    if (!account && symbol != "XDncXQIJUSk") return false;
    const auto error = [&](std::uint32_t code) {
        result = static_cast<std::uint64_t>(static_cast<std::int64_t>(
            static_cast<std::int32_t>(code)));
    };
    if (args[1] == 0) {
        error(0x80550003);
        return true;
    }


    constexpr std::array<std::uint8_t, 20> Empty{};
    const auto size = account ? sizeof(std::uint64_t) : Empty.size();
    error(write(args[1], Empty.data(), size) ? 0x80550006 : 0x80020101);
    return true;
}

}
