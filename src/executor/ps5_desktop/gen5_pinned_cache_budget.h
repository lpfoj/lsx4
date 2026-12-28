// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstddef>
#include <memory>
#include <mutex>
#include <utility>

namespace Lsx4::Ps5Desktop {



class Gen5PinnedCacheBudget {
    struct State {
        std::mutex mutex;
        std::size_t bytes{}, owners{};
    };
    std::shared_ptr<State> state_{std::make_shared<State>()};
    std::size_t max_bytes_, max_owners_;
    static void Release(const std::shared_ptr<State>& state, std::size_t bytes) noexcept {
        const std::lock_guard lock{state->mutex};
        state->bytes -= bytes;
        --state->owners;
    }
    template<class T> struct Owner {
        std::shared_ptr<State> state;
        std::size_t bytes;
        T value;
        Owner(std::shared_ptr<State> s, std::size_t n, T&& v)
            : state(std::move(s)), bytes(n), value(std::move(v)) {}
        ~Owner() { Release(state, bytes); }
    };
public:
    Gen5PinnedCacheBudget(std::size_t bytes, std::size_t owners)
        : max_bytes_(bytes), max_owners_(owners) {}
    std::pair<std::size_t,std::size_t> Live() const {
        const std::lock_guard lock{state_->mutex};
        return {state_->bytes,state_->owners};
    }
    bool CanAdmit(std::size_t bytes) const {
        const auto [live,count] = Live();
        return bytes <= max_bytes_ && live <= max_bytes_ - bytes && count < max_owners_;
    }
    template<class T> std::shared_ptr<const T> Make(T&& value, std::size_t bytes) {
        {
            const std::lock_guard lock{state_->mutex};
            if (bytes > max_bytes_ || state_->bytes > max_bytes_ - bytes ||
                    state_->owners >= max_owners_) return {};
            state_->bytes += bytes;
            ++state_->owners;
        }
        try {
            auto owner = std::make_shared<Owner<T>>(state_, bytes, std::move(value));
            const auto* pointer = &owner->value;
            return std::shared_ptr<const T>{std::move(owner), pointer};
        } catch (...) {
            Release(state_, bytes);
            throw;
        }
    }
};
}
