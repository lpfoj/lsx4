// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <chrono>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <string_view>

namespace Lsx4::Ps5Desktop::AvPlayer {



class BoundedProvenance {
    std::mutex mutex_;
    std::ofstream stream_;
    unsigned rows_{};
    std::uint64_t pid_{};
public:
    BoundedProvenance(const std::filesystem::path& root, std::uint64_t pid) : pid_(pid) {
        if(root.empty() || !pid)return;
        std::error_code error;
        const auto parent=root/"ps5-av-probes";
        std::filesystem::create_directories(parent,error);
        if(error)return;
        const auto directory=parent/std::to_string(pid);
        if(!std::filesystem::create_directory(directory,error) || error)return;
        stream_.open(directory/"events.log");
    }
    void Append(std::string_view what,std::int64_t a,std::int64_t b) {
        const std::lock_guard lock(mutex_);
        if(!stream_ || rows_>=2048u || what.empty() || what.size()>80u ||
            what.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789-")!=std::string_view::npos)return;
        const auto ms=std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::steady_clock::now().time_since_epoch()).count();
        stream_<<"pid="<<pid_<<" t="<<ms<<' '<<what<<" a="<<a<<" b="<<b<<'\n';
        ++rows_;stream_.flush();
    }
};
}
