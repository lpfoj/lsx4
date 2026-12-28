// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <cerrno>
#include <cstddef>
#include <cstdint>
#include <fstream>
#include <istream>
#include <limits>
#include <sstream>
#include <string>

namespace Lsx4::Ps5Desktop {



class Gen5FrameResourceBudget {
public:
    static constexpr std::size_t MiB=1024u*1024u;
    static constexpr std::size_t QualifiedImageBytes=512u*MiB;
    static constexpr std::size_t QualifiedPublicationBytes=768u*MiB;
    static constexpr std::size_t QualifiedReadbackBytes=768u*MiB;
    static constexpr std::size_t QualifiedAllocationBytes=256u*MiB;
    static constexpr std::size_t QualifiedAllocationEntries=128u;
    bool Qualified()const noexcept{return qualified_;}
    std::size_t ImageBytes()const noexcept{return qualified_?QualifiedImageBytes:128u*MiB;}
    std::size_t PublicationBytes()const noexcept{return qualified_?QualifiedPublicationBytes:320u*MiB;}
    std::size_t ReadbackBytes()const noexcept{return qualified_?QualifiedReadbackBytes:320u*MiB;}
    std::size_t AllocationBytes()const noexcept{return qualified_?QualifiedAllocationBytes:64u*MiB;}
    std::size_t AllocationEntries()const noexcept{return qualified_?QualifiedAllocationEntries:32u;}
    static Gen5FrameResourceBudget Select(bool selected,std::uint64_t total,
            std::uint64_t available)noexcept {
        constexpr std::uint64_t GiB=UINT64_C(1024)*1024u*1024u;
        Gen5FrameResourceBudget result;




        result.qualified_=selected&&total>=20u*GiB&&available>=12u*GiB&&available<=total;
        return result;
    }
    static Gen5FrameResourceBudget Parse(bool selected,std::istream& input)noexcept {
        if(!selected)return {};
        try {
            std::uint64_t total{},available{};
            bool saw_total{},saw_available{};
            std::string line;
            for(unsigned lines=0;lines<128u&&std::getline(input,line);++lines) {
                if(line.size()>4096u)return {};
                std::istringstream row(line);
                std::string key,value,unit,extra;
                if(!(row>>key))continue;
                if(key!="MemTotal:"&&key!="MemAvailable:")continue;
                if(!(row>>value>>unit)||unit!="kB"||(row>>extra)||value.empty())return {};
                std::uint64_t parsed{};
                for(const unsigned char digit:value) {
                    if(digit<'0'||digit>'9'||parsed>(UINT64_MAX-(digit-'0'))/10u)return {};
                    parsed=parsed*10u+(digit-'0');
                }
                if(!parsed||parsed>UINT64_MAX/1024u)return {};
                if(key=="MemTotal:") {
                    if(saw_total)return {};
                    total=parsed*1024u;saw_total=true;
                } else {
                    if(saw_available)return {};
                    available=parsed*1024u;saw_available=true;
                }
            }
            return saw_total&&saw_available?Select(true,total,available):Gen5FrameResourceBudget{};
        } catch(...) {return {};}
    }
    static Gen5FrameResourceBudget Read(bool selected)noexcept {
        if(!selected)return {};
        const int previous_errno=errno;
        Gen5FrameResourceBudget result;
        try {std::ifstream input("/proc/meminfo");if(input)result=Parse(true,input);}
        catch(...) {}
        errno=previous_errno;
        return result;
    }
private:
    bool qualified_{};
};
}
#endif
