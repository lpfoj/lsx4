// SPDX-License-Identifier: GPL-2.0-or-later
#include "executor/ps5_desktop/gen5_spirv_optimizer.h"
#ifdef LSX4_PS5_SPIRV_OPTIMIZER
#include "executor/ps5_desktop/gen5_spirv_local_arrays.h"
#include <spirv-tools/optimizer.hpp>
#include <spirv-tools/libspirv.hpp>
#include <algorithm>
#include <mutex>
#endif

namespace Lsx4::Ps5Desktop {
bool ShrinkGen5SpirvArraysCandidate(std::span<const std::uint32_t> original,
    std::vector<std::uint32_t>& output, std::uint64_t& bytes_before,
    std::uint64_t& bytes_after, std::string& error) {
    output.clear(); error.clear(); bytes_before=bytes_after=0;
#ifdef LSX4_PS5_SPIRV_OPTIMIZER
    if (original.size()<5u || original.size()>262144u || original[0]!=0x07230203u ||
        original[1]>0x00010300u) { error="array-input-contract"; return false; }
    struct Entry {
        std::vector<std::uint32_t> original, shrunk;
        std::uint64_t before{}, after{};
    };
    static std::mutex mutex;
    static std::vector<Entry> cache;
    static std::size_t cached_words{};
    const std::lock_guard lock(mutex);
    for (const auto& entry:cache) {
        if (entry.original.size()==original.size() &&
            std::equal(original.begin(),original.end(),entry.original.begin())) {
            output=entry.shrunk; bytes_before=entry.before; bytes_after=entry.after;
            return !output.empty();
        }
    }
    spvtools::SpirvTools validator(SPV_ENV_VULKAN_1_1);
    if (!validator.Validate(original.data(),original.size())) {
        error="array-input-validation"; return false;
    }
    std::vector<std::uint32_t> candidate;
    const auto result=SpirvLocalArrays::Shrink(original,candidate);
    bytes_before=result.bytes_before; bytes_after=result.bytes_after;
    if (result.changed && (candidate.size()>262144u || !validator.Validate(candidate))) {
        error="array-output-validation"; return false;
    }
    const auto cost=original.size()+candidate.size();
    if (cache.size()>=64u || cached_words+cost>2097152u) {cache.clear();cached_words=0;}
    cache.push_back({{original.begin(),original.end()},candidate,bytes_before,bytes_after});
    cached_words+=cost; output=std::move(candidate); return result.changed;
#else
    (void)original; error="array-shrink-not-built"; return false;
#endif
}
static bool OptimizeGen5SpirvCandidateBounded(std::span<const std::uint32_t> original,
    std::vector<std::uint32_t>& output, std::string& error, std::size_t word_limit) {
    output.clear();
    error.clear();
#ifdef LSX4_PS5_SPIRV_OPTIMIZER
    if (original.size()<5u || original.size()>word_limit || original[0]!=0x07230203u ||
        original[1]>0x00010300u) { error="optimizer-input-contract";return false; }
    struct Entry { std::vector<std::uint32_t> original, optimized; };
    static std::mutex mutex;
    static std::vector<Entry> cache;
    static std::size_t cached_words{};
    std::lock_guard lock(mutex);
    for (const auto& entry:cache) {
        if (entry.original.size()==original.size() &&
            std::equal(original.begin(),original.end(),entry.original.begin())) {


            if (entry.optimized.size() > word_limit) {
                error="optimizer-cached-output-contract";return false;
            }
            output=entry.optimized;return true;
        }
    }
    spvtools::Optimizer optimizer(SPV_ENV_VULKAN_1_1);
    optimizer.SetMessageConsumer([&](spv_message_level_t,const char*,const spv_position_t&,const char* message){
        if(error.empty()&&message)error=std::string(message).substr(0,256);
    });
    optimizer.RegisterPerformancePasses();
    const auto options=spvOptimizerOptionsCreate();
    if (!options) { error="optimizer-options";return false; }
    spvOptimizerOptionsSetRunValidator(options,true);
    spvOptimizerOptionsSetPreserveBindings(options,true);
    spvOptimizerOptionsSetPreserveSpecConstants(options,true);
    std::vector<std::uint32_t> candidate;
    const bool optimized=optimizer.Run(original.data(),original.size(),&candidate,options);
    spvOptimizerOptionsDestroy(options);
    if (!optimized || candidate.size()<5u || candidate.size()>word_limit ||
        candidate[0]!=original[0] || candidate[1]!=original[1]) {
        if(error.empty())error="optimizer-output-contract";return false;
    }
    spvtools::SpirvTools validator(SPV_ENV_VULKAN_1_1);
    if (!validator.Validate(candidate)) { error="optimizer-output-validation";return false; }


    const auto cost=original.size()+candidate.size();
    if (cache.size()>=32u || cached_words+cost>2097152u) { cache.clear();cached_words=0; }
    cache.push_back({{original.begin(),original.end()},candidate});
    cached_words+=cost;
    output=std::move(candidate);return true;
#else
    (void)original;(void)word_limit;error="optimizer-not-built";return false;
#endif
}

bool OptimizeGen5SpirvCandidate(std::span<const std::uint32_t> original,
    std::vector<std::uint32_t>& output, std::string& error) {
    return OptimizeGen5SpirvCandidateBounded(original, output, error, 262144u);
}

bool OptimizeGen5ComputeSpirvCandidate(std::span<const std::uint32_t> original,
    std::vector<std::uint32_t>& output, std::string& error) {
    return OptimizeGen5SpirvCandidateBounded(original, output, error, 524288u);
}
}
