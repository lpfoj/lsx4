// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstddef>
#include <cstdint>
#include <functional>
#include <span>
#include <string_view>

namespace Lsx4::Ps5Desktop::Json2 {

struct GuestAccess {
    std::function<bool(std::uint64_t, void*, std::size_t)> read;
    std::function<bool(std::uint64_t, const void*, std::size_t)> write;
    std::function<bool(std::uint64_t, std::size_t)> writable;
    std::function<std::uint64_t(std::size_t)> allocate;
    std::function<void(std::uint64_t)> release;

    std::function<bool(std::uint64_t)> executable;
    std::function<bool(std::uint64_t, std::span<const std::uint64_t>, std::uint64_t&)> invoke;
};
bool IsSymbol(std::string_view symbol);
bool Dispatch(std::string_view symbol, std::span<const std::uint64_t> args,
              std::uint64_t fp0, std::uint64_t& result, const GuestAccess& access);

void Reset();
}
