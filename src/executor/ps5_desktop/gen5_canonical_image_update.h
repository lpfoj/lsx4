// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "agc_native_swizzle.h"
#include <algorithm>
#include <cstring>
#include <list>
#include <memory>
#include <new>
#include <span>
#include <vector>

namespace Lsx4::Ps5Desktop {

#if defined(LSX4_PS5_DESKTOP_PATH)





template<class Outputs, class Immutable>
bool Gen5PrepareCanonicalHostWrite(Outputs& outputs, Immutable& immutable,
        std::uint64_t address, std::size_t bytes) noexcept {
    if (!address || !bytes || address > UINT64_MAX-bytes) return false;
    if (!outputs.CurrentGpuVersionOverlaps(address,bytes)) return true;
    if (!outputs.ObserveVirtual(address,bytes)) return false;
    return immutable.RelinquishVirtual(address,bytes);
}
#endif




class Gen5CanonicalImageUpdate {
public:
    struct Shape {
        std::uint32_t mode{}, width{}, height{}, element_bytes{};
        std::size_t guest_bytes{}, linear_bytes{};
        bool operator==(const Shape&) const = default;
    };
#if defined(LSX4_PS5_DESKTOP_PATH)
    struct PreservedRange { std::size_t offset{}, bytes{}; };
    bool HasPreservedMap() const noexcept { return preserved_valid_; }
    std::span<const PreservedRange> PreservedRanges() const noexcept { return preserved_; }
#endif
    using Split = void (*)(unsigned, unsigned, void*, void (*)(void*, unsigned, unsigned));



    struct Equation {
        std::array<std::uint32_t, 16> bits{};
        std::uint32_t block_bytes{};
    };
    using EquationProvider = bool (*)(std::uint32_t mode, std::uint32_t element_bytes, Equation&);
    static std::shared_ptr<const Gen5CanonicalImageUpdate> Create(const Shape& s,
            EquationProvider provider = nullptr) {
        constexpr std::size_t limit = 32u * 1024u * 1024u;
        if (!s.width || !s.height || s.width > 16384u || s.height > 16384u ||
                !std::has_single_bit(s.element_bytes) || s.element_bytes > 16u ||
                !s.guest_bytes || s.guest_bytes > limit ||
                std::uint64_t{s.width} * s.height * s.element_bytes != s.linear_bytes ||
                s.linear_bytes > s.guest_bytes) return {};
        const auto* equation = AgcNativeSwizzleEquation(s.mode, s.element_bytes);
        std::uint32_t block = 65536u;
        Equation provided;
        if (s.mode && !equation && provider && provider(s.mode, s.element_bytes, provided) &&
                (provided.block_bytes == 4096u || provided.block_bytes == 65536u)) {
            equation = &provided.bits;
            block = provided.block_bytes;
        }
        if (s.mode && !equation) return {};
        try {
            auto p = std::shared_ptr<Gen5CanonicalImageUpdate>(new Gen5CanonicalImageUpdate);
            p->shape_ = s;
            if (!s.mode) {
                const auto pitch = (std::uint64_t{s.width} * s.element_bytes + 255u) & ~UINT64_C(255);
                if (pitch * s.height != s.guest_bytes) return {};
                p->pitch_ = static_cast<std::uint32_t>(pitch);
#if defined(LSX4_PS5_DESKTOP_PATH)
                std::array<bool,512> preserved{};
                const auto row=std::size_t(s.width)*s.element_bytes;
                if (row<pitch) for (unsigned y=0;y<s.height;++y)
                    p->MarkPreserved(preserved,std::size_t(y)*pitch+row,pitch-row);
                p->FinishPreserved(preserved);
#endif
                return p;
            }
            const auto bits = std::countr_zero(block / s.element_bytes);
            p->block_width_ = 1u << ((bits + 1u) / 2u);
            p->block_height_ = 1u << (bits / 2u);
            const auto columns = (s.width + p->block_width_ - 1u) / p->block_width_;
            const auto rows = (s.height + p->block_height_ - 1u) / p->block_height_;
            if (std::uint64_t{columns} * rows * block != s.guest_bytes) return {};
            p->xs_.resize(s.width);
            p->ys_.resize(s.height);
            p->bases_.resize(s.height);
            for (unsigned x = 0; x < s.width; ++x)
                p->xs_[x] = (x / p->block_width_) * block + AgcNativeSwizzleTerm(*equation, x, 0);
            for (unsigned y = 0; y < s.height; ++y) {
                p->ys_[y] = AgcNativeSwizzleTerm(*equation, y, 12);
                p->bases_[y] = (y / p->block_height_) * columns * block;
            }



            std::vector<std::uint64_t> occupied((s.guest_bytes / s.element_bytes + 63u) / 64u);
            for (unsigned y = 0; y < s.height; ++y) for (unsigned x = 0; x < s.width; ++x) {
                const auto at = std::uint64_t{p->bases_[y]} + (p->xs_[x] ^ p->ys_[y]);
                if (at % s.element_bytes || at > s.guest_bytes - s.element_bytes) return {};
                const auto index = at / s.element_bytes;
                auto& word = occupied[index / 64u];
                const auto bit = UINT64_C(1) << (index % 64u);
                if (word & bit) return {};
                word |= bit;
            }
#if defined(LSX4_PS5_DESKTOP_PATH)




            std::array<bool,512> preserved{};
            const auto elements=s.guest_bytes/s.element_bytes;
            for (std::size_t i=0;i<occupied.size();++i) {
                const auto count=std::min<std::size_t>(64u,elements-i*64u);
                const auto mask=count==64u ? UINT64_MAX : (UINT64_C(1)<<count)-1u;
                if ((occupied[i]&mask)!=mask)
                    p->MarkPreserved(preserved,i*64u*s.element_bytes,count*s.element_bytes);
            }
            if (s.guest_bytes%s.element_bytes)
                p->MarkPreserved(preserved,elements*s.element_bytes,s.guest_bytes%s.element_bytes);
            p->FinishPreserved(preserved);
#endif


            for (unsigned bytes : {16u, 8u, 4u, 2u, 1u}) {
                if (bytes < s.element_bytes) continue;
                const auto low = bytes / s.element_bytes - 1u;
                const auto copy_bits = static_cast<unsigned>(std::countr_zero(bytes));
                const auto byte_bits = static_cast<unsigned>(std::countr_zero(s.element_bytes));
                bool contiguous = true;
                for (unsigned bit = 0; bit < 16u; ++bit) {
                    const auto ex = bit < byte_bits ? 0u : 1u << (bit - byte_bits);
                    if (bit < copy_bits) contiguous &= (*equation)[bit] == ex;
                    else contiguous &= ((*equation)[bit] & low) == 0u;
                }
                if (contiguous) { p->copy_bytes_ = bytes; break; }
            }
            if (!p->copy_bytes_) return {};
            return p;
        } catch (const std::bad_alloc&) { return {}; }
    }
    const Shape& Geometry() const noexcept { return shape_; }
    std::size_t MetadataBytes() const noexcept {
        return sizeof(*this) + (xs_.size() + ys_.size() + bases_.size()) * sizeof(std::uint32_t)
#if defined(LSX4_PS5_DESKTOP_PATH)
            + preserved_.capacity()*sizeof(PreservedRange)
#endif
            ;
    }
    static bool Disjoint(const void* a, std::size_t an, const void* b, std::size_t bn) noexcept {
        const auto av = reinterpret_cast<std::uintptr_t>(a), bv = reinterpret_cast<std::uintptr_t>(b);
        return a && b && av <= UINTPTR_MAX - an && bv <= UINTPTR_MAX - bn &&
            (av + an <= bv || bv + bn <= av);
    }
    bool ValidSpans(std::span<const std::uint8_t> linear, std::span<std::uint8_t> guest) const noexcept {
        return linear.size() == shape_.linear_bytes && guest.size() == shape_.guest_bytes &&
            Disjoint(linear.data(), linear.size(), guest.data(), guest.size());
    }



    void ApplyAdmitted(std::span<const std::uint8_t> linear,
                      std::span<std::uint8_t> guest, Split split = nullptr) const noexcept {
        if (!shape_.mode) {
            const auto row = std::size_t{shape_.width} * shape_.element_bytes;
            for (unsigned y = 0; y < shape_.height; ++y)
                std::memcpy(guest.data() + std::size_t{y} * pitch_, linear.data() + std::size_t{y} * row, row);
            return;
        }
        const auto execute = [&]<unsigned Copy>() {
            struct Work {
                const Gen5CanonicalImageUpdate& p;
                const std::uint8_t* source;
                std::uint8_t* destination;
                static void Rows(void* opaque, unsigned first, unsigned last) noexcept {
                    const auto& w = *static_cast<Work*>(opaque);
                    const auto& p = w.p;
                    const auto run = Copy / p.shape_.element_bytes;
                    for (unsigned ry = first; ry < last; ry += 16u) {
                        const auto end_y = std::min(ry + 16u, last);
                        for (unsigned rx = 0; rx < p.shape_.width; rx += p.block_width_) {
                            const auto end_x = std::min(rx + p.block_width_, p.shape_.width);
                            const auto full = end_x - (end_x - rx) % run;
                            for (unsigned y = ry; y < end_y; ++y) {
                                const auto source_row = std::size_t{y} * p.shape_.width * p.shape_.element_bytes;
                                unsigned x = rx;
                                for (; x < full; x += run)
                                    std::memcpy(w.destination + p.bases_[y] + (p.xs_[x] ^ p.ys_[y]),
                                        w.source + source_row + std::size_t{x} * p.shape_.element_bytes, Copy);
                                for (; x < end_x; ++x)
                                    std::memcpy(w.destination + p.bases_[y] + (p.xs_[x] ^ p.ys_[y]),
                                        w.source + source_row + std::size_t{x} * p.shape_.element_bytes,
                                        p.shape_.element_bytes);
                            }
                        }
                    }
                }
            } work{*this, linear.data(), guest.data()};
            const auto granule = std::max(16u, block_height_);
            if (split && shape_.linear_bytes >= 1048576u && shape_.height >= granule * 2u)
                split(shape_.height, granule, &work, Work::Rows);
            else Work::Rows(&work, 0u, shape_.height);
        };
        switch (copy_bytes_) {
        case 16: execute.template operator()<16>(); break;
        case 8: execute.template operator()<8>(); break;
        case 4: execute.template operator()<4>(); break;
        case 2: execute.template operator()<2>(); break;
        case 1: execute.template operator()<1>(); break;
        }
    }
private:
#if defined(LSX4_PS5_DESKTOP_PATH)
    static constexpr std::size_t PreserveBlock=65536u;
    void MarkPreserved(std::array<bool,512>& blocks,std::size_t offset,std::size_t bytes) const noexcept {
        if (!bytes) return;
        for (auto b=offset/PreserveBlock;b<=(offset+bytes-1u)/PreserveBlock;++b) blocks[b]=true;
    }
    void FinishPreserved(const std::array<bool,512>& blocks) {
        const auto count=(shape_.guest_bytes+PreserveBlock-1u)/PreserveBlock;
        for (std::size_t i=0;i<count;) {
            if (!blocks[i]) {++i;continue;}
            const auto first=i++;while(i<count&&blocks[i])++i;
            if (preserved_.size()==16u) {std::vector<PreservedRange>{}.swap(preserved_);return;}
            const auto offset=first*PreserveBlock;
            preserved_.push_back({offset,std::min(i*PreserveBlock,shape_.guest_bytes)-offset});
        }
        preserved_valid_=true;
    }
    std::vector<PreservedRange> preserved_;
    bool preserved_valid_{};
#endif
    Gen5CanonicalImageUpdate() = default;
    Shape shape_;
    std::vector<std::uint32_t> xs_, ys_, bases_;
    unsigned block_width_{}, block_height_{}, copy_bytes_{}, pitch_{};
};

class Gen5CanonicalImageUpdateCache {
public:
    std::shared_ptr<const Gen5CanonicalImageUpdate> Find(const Gen5CanonicalImageUpdate::Shape& shape) {
        for (auto it = entries_.begin(); it != entries_.end(); ++it) if ((*it)->Geometry() == shape) {
            auto result = *it; entries_.splice(entries_.begin(), entries_, it); return result;
        }
        auto plan = Gen5CanonicalImageUpdate::Create(shape, provider_);
        if (!plan) return {};
        try {
            if (entries_.size() == 32u) entries_.pop_back();
            entries_.push_front(plan);
        } catch (const std::bad_alloc&) {}
        return plan;
    }
    void Clear() { entries_.clear(); }
    void SetEquationProvider(Gen5CanonicalImageUpdate::EquationProvider provider) {
        if (provider_ != provider) entries_.clear();
        provider_ = provider;
    }
private:
    Gen5CanonicalImageUpdate::EquationProvider provider_{};

    std::list<std::shared_ptr<const Gen5CanonicalImageUpdate>> entries_;
};
}
