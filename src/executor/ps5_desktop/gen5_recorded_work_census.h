// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <cstddef>
#include <cstdint>

namespace Lsx4::Ps5Desktop {



class Gen5RecordedWorkCensus {
public:
    static constexpr std::size_t Capacity = 256;
    static constexpr std::uint64_t EventLimit = 2000000;
    enum Kind : unsigned { DirectPass, MergedPass, ImageCopy, BufferToImage,
        ImageToBuffer, BlitSource, BlitDestination, Dispatch, BufferCopy };
    struct Key {
        unsigned kind{},x{},y{},z{},flags{};
        bool operator==(const Key&) const = default;
    };
    struct Row {Key key;std::uint64_t calls{},units{};};
private:
    std::array<Row,Capacity> rows_{};
    std::size_t size_{};
    std::uint64_t events_{},overflow_{},refused_{};
    bool started_{},closed_{};
public:
    bool Observe(bool selected,Key key,std::uint64_t units=1) noexcept {
        if(closed_)return false;
        if(!selected){if(started_)closed_=true;return false;}
        started_=true;
        if(events_==EventLimit){++refused_;return false;}
        ++events_;
        for(std::size_t i=0;i<size_;++i)if(rows_[i].key==key){
            if(rows_[i].units>UINT64_MAX-units){++refused_;return false;}
            ++rows_[i].calls;rows_[i].units+=units;return true;
        }
        if(size_==Capacity){++overflow_;return false;}
        rows_[size_++]={key,1,units};return true;
    }
    bool Closed()const noexcept{return closed_;}
    bool Started()const noexcept{return started_;}
    std::size_t Size()const noexcept{return size_;}
    const Row& At(std::size_t i)const noexcept{return rows_[i];}
    std::uint64_t Events()const noexcept{return events_;}
    std::uint64_t Overflow()const noexcept{return overflow_;}
    std::uint64_t Refused()const noexcept{return refused_;}
};
}
