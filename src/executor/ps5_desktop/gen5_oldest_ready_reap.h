// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <algorithm>
#include <array>
#include <cstddef>

namespace Lsx4::Ps5Desktop {





template<class Cohort,std::size_t Count,class Validate,class Poll,class Reap>
bool Gen5ReapOldestReady(std::array<Cohort,Count>& cohorts,
        Validate&& validate,Poll&& poll,Reap&& reap) {
    std::array<Cohort*,Count> ordered{};
    std::size_t count{};
    for (auto& c:cohorts) if(c.occupied) {
        if (!validate(c)) return false;
        ordered[count++]=&c;
    }
    std::sort(ordered.begin(),ordered.begin()+count,[](const auto* a,const auto* b){
        return a->sequence<b->sequence;
    });
    for(std::size_t i=1;i<count;++i)
        if(ordered[i-1]->sequence==ordered[i]->sequence) return false;
    for(std::size_t i=0;i<count;++i) {
        auto& c=*ordered[i];
        if (!poll(c)) break;
        if (!reap(c) || c.occupied) return false;
    }
    return true;
}
}
#endif
