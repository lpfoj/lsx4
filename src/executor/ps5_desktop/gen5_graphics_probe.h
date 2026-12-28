// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstdint>
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <string>
#include <sstream>

namespace Lsx4::Ps5Desktop {


class Gen5GraphicsProbe {
    std::mutex mutex;
    std::ofstream stream;
    unsigned normal{},important{};
public:
    Gen5GraphicsProbe(const std::filesystem::path& root,std::uint64_t owner) {
        std::error_code error;
        if (!owner || !std::filesystem::is_regular_file(root/"diag-ps5-agc-state-trace",error)) return;
        const auto parent=root/"ps5-graphics-probes";
        std::filesystem::create_directories(parent,error);
        if(error)return;
        const auto folder=parent/std::to_string(owner);
        if(!std::filesystem::create_directory(folder,error)||error)return;
        stream.open(folder/"events.log",std::ios::out);
    }
    bool Append(const std::string& line,bool fault=false) {
        std::lock_guard lock(mutex);
        auto& count=fault?important:normal;
        if(!stream || line.size()>1024u || count>=(fault?16u:128u))return false;
        ++count;stream<<line<<'\n';stream.flush();return bool(stream);
    }
    template<class Program>
    void AppendProgramResources(const Program& program,const char* stage) {

        const auto descriptor=[](auto& text,const auto& resource) {
            text<<" descriptor="<<std::hex;
            for(auto word:resource.descriptor)text<<word<<',';
        };
        for(std::size_t i=0;i<std::min<std::size_t>(program.buffers.size(),4);++i) {
            const auto& resource=program.buffers[i];std::ostringstream text;
            text<<"buffer stage="<<stage<<" i="<<i<<" address="<<resource.guest_address
                <<" bytes="<<resource.byte_count<<" rwa="<<resource.read<<resource.written<<resource.atomic;
            descriptor(text,resource);if(!Append(text.str(),true))return;
        }
        for(std::size_t i=0;i<std::min<std::size_t>(program.images.size(),4);++i) {
            const auto& resource=program.images[i];std::ostringstream text;
            text<<"image stage="<<stage<<" i="<<i<<" address="<<resource.guest_address
                <<" extent="<<resource.width<<'x'<<resource.height<<'x'<<resource.depth
                <<" type="<<resource.type<<" format="<<resource.format<<" tile="<<resource.tile_mode
                <<" rwa="<<resource.read<<resource.written<<resource.atomic;
            descriptor(text,resource);if(!Append(text.str(),true))return;
        }
        for(std::size_t i=0;i<std::min<std::size_t>(program.samplers.size(),2);++i) {
            std::ostringstream text;text<<"sampler stage="<<stage<<" i="<<i;
            descriptor(text,program.samplers[i]);if(!Append(text.str(),true))return;
        }
    }
};
}
