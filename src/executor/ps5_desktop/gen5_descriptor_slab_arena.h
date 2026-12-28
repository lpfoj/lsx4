// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <array>
#include <cstdint>
#include <memory>
#include <new>
#include <utility>

namespace Lsx4::Ps5Desktop {





template<class Device, class Pool, std::size_t MaxSlabs = 8>
class Gen5DescriptorSlabArena {
public:
    static constexpr std::uint32_t SetCapacity = 1024;

    static constexpr std::array<std::uint32_t, 4> DescriptorCapacity{8192,1024,1024,8192};
    struct Slab {
        Device device{};
        Pool pool{};
        std::uint64_t generation{};
        std::uint32_t sets{};
        std::array<std::uint32_t,4> used{};
        bool sealed{};
    };
    using Pin = std::shared_ptr<const Slab>;
    struct Statistics { std::uint64_t requests{}, allocations{}, creates{}, resets{}, refusals{}; } stats;

    template<class Create, class Reset, class Allocate, class Destroy>
    bool Commit(Device device, std::uint64_t generation, std::uint32_t sets,
                const std::array<std::uint32_t,4>& counts, Pin& output,
                Create&& create, Reset&& reset, Allocate&& allocate, Destroy destroy) {
        if(!device || !generation || !sets || sets>2 || output) return false;
        bool any{};
        for(std::size_t i=0;i<counts.size();++i) {
            if(counts[i]>DescriptorCapacity[i])return false;
            any|=counts[i]!=0;
        }
        if(!any)return false;
        ++stats.requests;
        auto fits=[&](const Slab& slab) {
            if(slab.device!=device || slab.generation!=generation || slab.sealed ||
               slab.sets>SetCapacity-sets)return false;
            for(std::size_t i=0;i<counts.size();++i)
                if(slab.used[i]>DescriptorCapacity[i]-counts[i])return false;
            return true;
        };
        std::size_t selected=MaxSlabs;

        if(current_<MaxSlabs && slabs_[current_] && fits(*slabs_[current_]))selected=current_;
        else {
            if(current_<MaxSlabs && slabs_[current_])slabs_[current_]->sealed=true;
            for(std::size_t i=0;i<MaxSlabs;++i) {
                if(!slabs_[i] || slabs_[i].use_count()!=1)continue;
                auto& slab=*slabs_[i];
                if(slab.device!=device || slab.generation!=generation)continue;


                if(!reset(slab.pool)) {slabs_[i].reset();continue;}
                slab.sets=0;slab.used={};slab.sealed=false;++stats.resets;
                selected=i;break;
            }
            if(selected==MaxSlabs) {
                for(std::size_t i=0;i<MaxSlabs;++i)if(!slabs_[i]){selected=i;break;}
                if(selected==MaxSlabs){++stats.refusals;return false;}
                Pool pool{};
                if(!create(pool) || !pool){++stats.refusals;return false;}
                auto* raw=new(std::nothrow) Slab{device,pool,generation};
                if(!raw){destroy(device,pool);++stats.refusals;return false;}
                try {
                    slabs_[selected]=std::shared_ptr<Slab>(raw,
                        [destroy](Slab* slab) noexcept {
                            destroy(slab->device,slab->pool);delete slab;
                        });
                } catch(const std::bad_alloc&) {

                    ++stats.refusals;return false;
                }
                ++stats.creates;
            }
        }
        current_=selected;
        auto& slab=*slabs_[selected];
        if(!allocate(slab.pool)) {

            slab.sealed=true;++stats.refusals;return false;
        }
        slab.sets+=sets;
        for(std::size_t i=0;i<counts.size();++i)slab.used[i]+=counts[i];
        output=slabs_[selected];++stats.allocations;return true;
    }
    void Clear() noexcept {
        for(auto& slab:slabs_)slab.reset();
        current_=MaxSlabs;
    }
private:
    std::array<std::shared_ptr<Slab>,MaxSlabs> slabs_{};
    std::size_t current_{MaxSlabs};
};
}
#endif
