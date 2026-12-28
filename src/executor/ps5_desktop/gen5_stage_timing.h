// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <cstdint>
#include <time.h>
#include <filesystem>
#include <fstream>
#include <string>

namespace Lsx4::Ps5Desktop {


class Gen5PerformanceProbe {
    std::ofstream stream;
    unsigned lines{};
    unsigned limit{12000u};
public:
    enum class Channel { Stages, Allocations };
    Gen5PerformanceProbe(const std::filesystem::path& root,std::uint64_t pid,
            Channel channel=Channel::Stages){
        std::error_code error;
        const auto parent=root/(channel==Channel::Stages?"ps5-performance-probes":"ps5-allocation-probes");
        if(channel==Channel::Allocations)limit=2048u;
        std::filesystem::create_directories(parent,error);
        if(error)return;
        const auto dir=parent/std::to_string(pid);
        if(!std::filesystem::create_directory(dir,error)||error)return;
        stream.open(dir/"events.log");
    }
    void Append(const std::string& line,bool important=false){
        if(!stream||lines>=limit||line.size()>2048u)return;
        stream<<line<<'\n';++lines;
        if(important||lines%16u==0u)stream.flush();
    }
};


class Gen5StageTiming {
public:
    using Sample = std::array<std::uint64_t, 2>;
    explicit Gen5StageTiming(bool enabled) : enabled_(enabled) {
        if (enabled_) previous_ = Now();
    }
    void Mark(unsigned stage) {
        if (!enabled_ || stage >= wall.size()) return;
        const auto now = Now();
        wall[stage] += (now[0] - previous_[0]) / 1000;
        cpu[stage] += (now[1] - previous_[1]) / 1000;
        previous_ = now;
    }
    std::array<std::uint64_t, 6> wall{}, cpu{};
private:
    static Sample Now() {
        timespec wall{}, cpu{};
        clock_gettime(CLOCK_MONOTONIC, &wall);
        clock_gettime(CLOCK_THREAD_CPUTIME_ID, &cpu);
        return {std::uint64_t(wall.tv_sec) * 1000000000 + wall.tv_nsec,
                std::uint64_t(cpu.tv_sec) * 1000000000 + cpu.tv_nsec};
    }
    bool enabled_{};
    Sample previous_{};
};
}
