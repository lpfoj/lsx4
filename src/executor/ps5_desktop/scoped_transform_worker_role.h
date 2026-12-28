// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

namespace Lsx4::Ps5Desktop {



template<class Backend>
class ScopedTransformWorkerRole {
public:
    ScopedTransformWorkerRole(bool enabled,Backend& backend):backend_(backend) {
        if(enabled && backend_.Capture(saved_)) {
            restore_=true;
            backend_.EnterCompute();
        }
    }
    ~ScopedTransformWorkerRole(){if(restore_)backend_.Restore(saved_);}
    ScopedTransformWorkerRole(const ScopedTransformWorkerRole&)=delete;
    ScopedTransformWorkerRole& operator=(const ScopedTransformWorkerRole&)=delete;
private:
    Backend& backend_;
    typename Backend::Placement saved_{};
    bool restore_{};
};
}
