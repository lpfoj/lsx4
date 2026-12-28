// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <vulkan/vulkan.h>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <memory>
#include <span>
#include <unordered_map>
#include <vector>

namespace Lsx4::Ps5Desktop {




class Gen5AsyncTileQuery {
public:
    static constexpr unsigned Capacity = 8192;
    struct Shape {std::uint64_t frame{};unsigned width{},height{},draws{},attachments{},colors{};};
    struct Token {unsigned slot{};bool valid{};};
    struct Observation {Shape shape;unsigned slot{};bool valid{};double nanoseconds{};
        std::uint64_t first{},last{};};
private:
    struct Row {Shape shape;std::chrono::steady_clock::time_point host;
        unsigned marks{};bool submitted{};};
    struct State {
        VkDevice device{};VkQueryPool pool{};std::uint64_t generation{};
        unsigned bits{};double period{};
        std::vector<Row> rows;
        std::unordered_map<VkCommandBuffer,unsigned> commands;


    };
    std::shared_ptr<State> state_;
    bool refused_{};
public:
    Gen5AsyncTileQuery() = default;
    Gen5AsyncTileQuery(const Gen5AsyncTileQuery&) = delete;
    Gen5AsyncTileQuery& operator=(const Gen5AsyncTileQuery&) = delete;
    Gen5AsyncTileQuery(Gen5AsyncTileQuery&&) = default;
    Gen5AsyncTileQuery& operator=(Gen5AsyncTileQuery&&) = default;
    template<class Api>
    Token Prepare(const Api& api,VkDevice device,VkCommandBuffer command,
            std::uint64_t generation,unsigned bits,double period,bool selected,Shape shape) noexcept {
        if (!selected || refused_ || !device || !command || !generation || !bits || bits>64 ||
                !std::isfinite(period) || period<=0 || !api.vkCreateQueryPool || !api.vkDestroyQueryPool ||
                !api.vkCmdResetQueryPool || !api.vkCmdWriteTimestamp || !api.vkGetQueryPoolResults) return {};
        if (!state_) {
            try {
                auto fresh=std::make_shared<State>();
                fresh->rows.reserve(Capacity);fresh->commands.reserve(Capacity);
                const VkQueryPoolCreateInfo info{VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO,
                    nullptr,0,VK_QUERY_TYPE_TIMESTAMP,Capacity*2u,0};
                if (api.vkCreateQueryPool(device,&info,nullptr,&fresh->pool)!=VK_SUCCESS) {
                    refused_=true;return {};
                }
                fresh->device=device;fresh->generation=generation;fresh->bits=bits;fresh->period=period;
                state_=std::move(fresh);
            } catch (...) {refused_=true;return {};}
        }
        auto& s=*state_;
        if (s.device!=device || s.generation!=generation || s.bits!=bits || s.period!=period ||
                s.rows.size()==Capacity || s.commands.contains(command)) return {};
        const auto slot=static_cast<unsigned>(s.rows.size());
        try {s.commands.emplace(command,slot);}catch(...){refused_=true;return {};}
        s.rows.push_back({shape,std::chrono::steady_clock::now(),0,false});
        return {slot,true};
    }
    template<class Api>
    void Mark(const Api& api,VkCommandBuffer command,Token token,bool begin) noexcept {
        if (!token.valid || !state_ || token.slot>=state_->rows.size()) return;
        auto& s=*state_;const auto found=s.commands.find(command);
        if (found==s.commands.end() || found->second!=token.slot) return;
        auto& row=s.rows[token.slot];
        if (begin && !row.marks) {
            api.vkCmdResetQueryPool(command,s.pool,token.slot*2u,2u);
            api.vkCmdWriteTimestamp(command,VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT,s.pool,token.slot*2u);
            row.marks=1;
        } else if (!begin && row.marks==1) {
            api.vkCmdWriteTimestamp(command,VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT,s.pool,token.slot*2u+1u);
            row.marks=3;
        }
    }
    void Cancel(VkCommandBuffer command) noexcept {
        if (state_) state_->commands.erase(command);
    }
    void SelectSubmitted(std::span<const VkCommandBuffer> commands) noexcept {
        if (!state_) return;
        for (auto command:commands) {
            const auto found=state_->commands.find(command);
            if (found!=state_->commands.end()) state_->rows[found->second].submitted=true;
        }
    }
    template<class Api>
    Observation CompleteRetired(const Api& api,VkCommandBuffer command,bool successful_retirement) noexcept {
        if (!state_) return {};
        auto& s=*state_;const auto found=s.commands.find(command);
        if (found==s.commands.end()) return {};
        const unsigned slot=found->second;const auto row=s.rows[slot];s.commands.erase(found);
        Observation out{row.shape,slot};
        if (!successful_retirement || !row.submitted || row.marks!=3) return out;
        const auto host_ns=std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-row.host).count();
        if (!std::isfinite(host_ns) || host_ns<0 || host_ns>=std::ldexp(s.period,int(s.bits))) return out;
        std::array<std::uint64_t,4> values{};
        const auto result=api.vkGetQueryPoolResults(s.device,s.pool,slot*2u,2u,sizeof(values),
            values.data(),sizeof(std::uint64_t)*2u,
            VK_QUERY_RESULT_64_BIT|VK_QUERY_RESULT_WITH_AVAILABILITY_BIT);
        if (result!=VK_SUCCESS || !values[1] || !values[3]) return out;
        const auto mask=s.bits==64?UINT64_MAX:((UINT64_C(1)<<s.bits)-1u);
        out.first=values[0]&mask;out.last=values[2]&mask;
        out.nanoseconds=double((out.last-out.first)&mask)*s.period;
        out.valid=std::isfinite(out.nanoseconds);
        return out;
    }
    template<class Api>
    bool CloseAfterDeviceRetirement(const Api& api,VkDevice device) noexcept {
        if (!state_) return true;
        if (state_->device!=device) return false;
        api.vkDestroyQueryPool(device,state_->pool,nullptr);
        state_->pool={};state_.reset();refused_=false;return true;
    }
};
}
#endif
