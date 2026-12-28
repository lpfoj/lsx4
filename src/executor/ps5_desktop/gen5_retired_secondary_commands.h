// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_retired_command_cache.h"
#include <vulkan/vulkan.h>
#include <array>
#include <cassert>
#include <utility>

namespace Lsx4::Ps5Desktop {



template<VkCommandBufferLevel Level> class Gen5RetiredCommandBuffers {
public:
    static constexpr std::size_t Capacity=128;
    struct Resource {VkDevice device{};VkCommandPool pool{};std::uint64_t generation{};VkCommandBuffer command{};};
    struct Statistics {std::uint64_t requests{},hits{},returns{},refusals{},reset_failures{};}stats;
private:
    std::array<Resource,Capacity> idle_{};
    std::size_t size_{};
    bool closed_{};
public:
    static constexpr VkCommandBufferLevel CommandLevel=Level;
    Gen5RetiredCommandBuffers()=default;
    Gen5RetiredCommandBuffers(const Gen5RetiredCommandBuffers&)=delete;
    Gen5RetiredCommandBuffers& operator=(const Gen5RetiredCommandBuffers&)=delete;
    Gen5RetiredCommandBuffers(Gen5RetiredCommandBuffers&& other)noexcept{*this=std::move(other);}
    Gen5RetiredCommandBuffers& operator=(Gen5RetiredCommandBuffers&& other)noexcept{


        assert(size_==0);
        idle_=std::exchange(other.idle_,{});size_=std::exchange(other.size_,0);
        closed_=std::exchange(other.closed_,true);stats=other.stats;return *this;
    }
    template<class Reset,class Destroy>
    bool Take(bool selected,VkDevice device,VkCommandPool pool,std::uint64_t generation,
            bool failed,Resource& output,Reset reset,Destroy destroy){
        if(!selected||closed_||!device||!pool||!generation||failed||output.command)return false;
        ++stats.requests;
        for(std::size_t i=size_;i>0;--i){const auto at=i-1;const auto& candidate=idle_[at];
            if(candidate.device!=device||candidate.pool!=pool||candidate.generation!=generation)continue;
            auto resource=candidate;idle_[at]=idle_[--size_];idle_[size_]={};

            if(!reset(resource)){++stats.reset_failures;destroy(resource);return false;}
            output=resource;++stats.hits;return true;
        }
        return false;
    }
    bool Return(bool selected,VkDevice device,VkCommandPool pool,std::uint64_t generation,
            Resource& resource,const Gen5CommandRetirementProof& proof)noexcept{
        if(!selected||closed_||!device||!pool||!generation||resource.device!=device||resource.pool!=pool||
                resource.generation!=generation||!resource.command||!proof.submitted||!proof.retired||
                !proof.operation_succeeded||proof.queued_owner||proof.permanently_failed||size_==Capacity){
            ++stats.refusals;return false;
        }
        for(std::size_t i=0;i<size_;++i)if(idle_[i].command==resource.command){++stats.refusals;return false;}
        idle_[size_++]=std::exchange(resource,{});++stats.returns;return true;
    }
    template<class Destroy>void Close(Destroy destroy){
        closed_=true;while(size_)destroy(idle_[--size_]);idle_={};
    }
    std::size_t Count()const noexcept{return size_;}
};
using Gen5RetiredSecondaryCommands=Gen5RetiredCommandBuffers<VK_COMMAND_BUFFER_LEVEL_SECONDARY>;
using Gen5RetiredPrimaryCommands=Gen5RetiredCommandBuffers<VK_COMMAND_BUFFER_LEVEL_PRIMARY>;
}
#endif
