// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
namespace Lsx4::Ps5Desktop {


class Gen5PendingShaderOrder {
public:
    void Defer() noexcept { pending_ = true; }
    bool Pending() const noexcept { return pending_; }
    void CommitRecorded(bool recorded, bool ordered_owner) noexcept {
        if (recorded && ordered_owner) pending_ = false;
    }
    void Retired(bool real_retirement) noexcept {
        if (real_retirement) pending_ = false;
    }
private:
    bool pending_{};
};
}
#endif
