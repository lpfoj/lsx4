// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

namespace Lsx4::Ps5Desktop {





template<class Backend>
class ScopedSubmitThreadRole {
public:
    ScopedSubmitThreadRole(bool enabled, Backend& backend) : backend_(backend) {
        if (enabled && backend_.Capture(saved_)) {
            restore_ = true;
            backend_.EnterGraphics();
        }
    }
    ~ScopedSubmitThreadRole() {
        if (restore_) backend_.Restore(saved_);
    }
    ScopedSubmitThreadRole(const ScopedSubmitThreadRole&) = delete;
    ScopedSubmitThreadRole& operator=(const ScopedSubmitThreadRole&) = delete;
private:
    Backend& backend_;
    typename Backend::Placement saved_{};
    bool restore_{};
};

}
