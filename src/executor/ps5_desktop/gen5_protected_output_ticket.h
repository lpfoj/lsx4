// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <cstdint>
namespace Lsx4::Ps5Desktop {


struct Gen5ProtectedOutputTicket {
    const void* gate{};
    std::uint64_t version{}, address{}, bytes{}, mapping_owner{};
    explicit operator bool() const noexcept { return gate != nullptr; }
};
enum class Gen5DeferOutputResult { Fallback, Protected, Fatal };
}
#endif
