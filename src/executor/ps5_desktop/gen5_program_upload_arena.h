// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <memory>
#include <span>
#include <type_traits>
#include <utility>

namespace Lsx4::Ps5Desktop {





template<class Resource, class Destroy, std::size_t ChunkBytes = 1024u*1024u,
         std::size_t MaxChunks = 16>
class Gen5ProgramUploadArena {
    static_assert(ChunkBytes && MaxChunks && ChunkBytes <= SIZE_MAX/MaxChunks);
    static_assert(std::is_nothrow_invocable_v<Destroy&, Resource&>);
    struct Owner {
        Resource resource{};
        Destroy destroy;
        std::size_t cursor{};
        explicit Owner(Destroy d) noexcept : destroy(std::move(d)) {}
        ~Owner() noexcept { destroy(resource); }
    };
    std::array<std::shared_ptr<Owner>,MaxChunks> chunks_{};
    bool open_{};
    bool closed_{};
    std::uintptr_t device_{};
    std::uint64_t generation_{};
public:
    Gen5ProgramUploadArena() noexcept=default;
    Gen5ProgramUploadArena(const Gen5ProgramUploadArena&)=delete;
    Gen5ProgramUploadArena& operator=(const Gen5ProgramUploadArena&)=delete;
    Gen5ProgramUploadArena(Gen5ProgramUploadArena&&) noexcept=default;
    Gen5ProgramUploadArena& operator=(Gen5ProgramUploadArena&&) noexcept=default;
    static constexpr std::size_t BudgetBytes=ChunkBytes*MaxChunks;
    struct Statistics {std::uint64_t uploads{},bytes{},allocations{},rewinds{},refusals{};} stats;
    bool Open(std::uintptr_t device,std::uint64_t generation) noexcept {
        if (!device || !generation || closed_) return false;
        if (open_) return device==device_ && generation==generation_;
        for (const auto& p:chunks_) if(p) return false;
        device_=device;generation_=generation;open_=true;return true;
    }
    template<class Create,class Produce>
    bool UploadFresh(std::uintptr_t device,std::uint64_t generation,
            std::size_t size,std::size_t alignment,
            Create&& create,Destroy destroy,Produce&& produce,Resource& output) noexcept {
        if (!open_ || device!=device_ || generation!=generation_ || !size ||
                size>ChunkBytes || !alignment ||
                alignment>ChunkBytes || (alignment&(alignment-1u))) {++stats.refusals;return false;}
        try {
            for (auto& p:chunks_) {
                if (!p) {
                    auto owner=std::make_shared<Owner>(destroy);
                    if (!create(ChunkBytes,owner->resource) || !owner->resource.map ||
                            !owner->resource.buffer || owner->resource.capacity<ChunkBytes ||
                            owner->resource.allocation_bytes>ChunkBytes || owner->resource.readonly_pin) {
                        ++stats.refusals;return false;
                    }
                    p=std::move(owner);++stats.allocations;
                }
                if (p->cursor>ChunkBytes || p->cursor>SIZE_MAX-(alignment-1u)) {
                    ++stats.refusals;return false;
                }
                auto offset=(p->cursor+alignment-1u)&~(alignment-1u);
                if (offset>ChunkBytes || size>ChunkBytes-offset) {
                    if (p.use_count()!=1) continue;


                    offset=0;p->cursor=0;++stats.rewinds;
                }
                auto view=p->resource;
                view.map=static_cast<std::uint8_t*>(p->resource.map)+offset;
                view.size=size;view.descriptor_offset=offset;




                view.allocation_bytes=size;view.capacity=size;
                view.readonly_pin=std::shared_ptr<const void>(p,&p->resource);



                if (!produce(std::span(static_cast<std::uint8_t*>(view.map),size))) {
                    ++stats.refusals;return false;
                }
                p->cursor=offset+size;output=std::move(view);
                ++stats.uploads;stats.bytes+=size;return true;
            }
        } catch (...) {++stats.refusals;return false;}
        ++stats.refusals;return false;
    }
    template<class Create>
    bool Upload(std::uintptr_t device,std::uint64_t generation,
            std::span<const std::uint8_t> bytes,std::size_t alignment,
            Create&& create,Destroy destroy,Resource& output) noexcept {
        if (!bytes.data()) {++stats.refusals;return false;}
        return UploadFresh(device,generation,bytes.size(),alignment,
            std::forward<Create>(create),std::move(destroy),[&](auto target) {
                std::memcpy(target.data(),bytes.data(),bytes.size());return true;
            },output);
    }
    void Close() noexcept {
        open_=false;closed_=true;
        for(auto& p:chunks_)p.reset();
    }
};
}
#endif
