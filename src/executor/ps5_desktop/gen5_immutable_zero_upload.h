// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#if defined(LSX4_PS5_DESKTOP_PATH)
#include <array>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <new>
#include <span>

namespace Lsx4::Ps5Desktop {











class Gen5ImmutableZeroUpload {
    struct ConstructionToken {
    private:
        ConstructionToken() noexcept = default;
        friend class Gen5ImmutableZeroUpload;
    };
public:
    static constexpr std::size_t MaxBytes = 32u * 1024u * 1024u;
    class Owner {
        std::array<std::uint8_t, MaxBytes> bytes_{};
    public:


        explicit Owner(ConstructionToken) noexcept {}
        Owner(const Owner&) = delete;
        Owner& operator=(const Owner&) = delete;
        std::span<const std::uint8_t> Bytes() const noexcept { return bytes_; }
    };
    using Pin = std::shared_ptr<const Owner>;

    Gen5ImmutableZeroUpload() noexcept = default;
    Gen5ImmutableZeroUpload(const Gen5ImmutableZeroUpload&) = delete;
    Gen5ImmutableZeroUpload& operator=(const Gen5ImmutableZeroUpload&) = delete;
    Gen5ImmutableZeroUpload(Gen5ImmutableZeroUpload&&) = delete;
    Gen5ImmutableZeroUpload& operator=(Gen5ImmutableZeroUpload&&) = delete;

    Pin TryGet(std::size_t requested_bytes) noexcept {
        if (!requested_bytes || requested_bytes > MaxBytes) return {};
        if (!owner_) {
            try { owner_ = std::make_shared<Owner>(ConstructionToken{}); }
            catch (const std::bad_alloc&) { return {}; }
        }
        return owner_;
    }
private:
    Pin owner_;
};
}
#endif                         
