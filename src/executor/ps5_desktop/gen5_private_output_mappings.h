// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_gpu_output_authority.h"
#include "gen5_protected_output_ticket.h"
#include <algorithm>
#include <array>
#include <memory>
#include <map>
#include <vector>
namespace Lsx4::Ps5Desktop {




class Gen5PrivateOutputMappings {
public:
    static constexpr std::size_t MaxExposureRanges = 128;
    struct Statistics {
        std::uint64_t exposures{}, gap_coalescences{}, disabled_owners{};
    };
    struct Mapping {
        Gen5GpuOutputAuthority::View view;
        std::uint64_t registry_owner{};
        bool admitted{true};
        std::vector<std::pair<std::uint64_t, std::uint64_t>> exposed;
    };
    using Pin = std::shared_ptr<Mapping>;






    class ProducerReceipt {
    public:
        explicit operator bool() const noexcept { return bool(mapping_); }
        const Gen5GpuOutputAuthority::Range& Range() const noexcept { return range_; }
        std::uint64_t RegistryOwner() const noexcept { return registry_owner_; }
        std::shared_ptr<const void> MetadataPin() const noexcept { return mapping_; }
        const Gen5ProtectedOutputTicket& InitialGpuTicket() const noexcept { return input_ticket_; }
    private:
        friend class Gen5PrivateOutputMappings;
        Pin mapping_;
        Gen5GpuOutputAuthority::Range range_{};
        std::uint64_t registry_owner_{};
        Gen5ProtectedOutputTicket input_ticket_{};
    };
    ProducerReceipt CaptureProducer(std::uint64_t address, std::uint64_t bytes,
            std::uint64_t registry_owner, std::size_t page) const noexcept {
        ProducerReceipt receipt;
        if ((page != 4096 && page != 16384) || (address | bytes) % page) return receipt;
        if (auto pin = Find(address, bytes, registry_owner)) {
            receipt.range_ = {address, bytes, address - pin->view.address, pin->view.physical_owner};
            receipt.registry_owner_ = registry_owner;
            receipt.mapping_ = std::move(pin);
        }
        return receipt;
    }





    ProducerReceipt CaptureProtectedProducer(const Gen5ProtectedOutputTicket& ticket,
            std::size_t page) const noexcept {
        if (!ticket) return {};
        auto receipt = CaptureProducer(ticket.address, ticket.bytes, ticket.mapping_owner, page);
        if (receipt) receipt.input_ticket_ = ticket;
        return receipt;
    }



    bool RevalidateProducer(const ProducerReceipt& receipt,
            std::uint64_t registry_owner) const noexcept {
        if (!receipt || !registry_owner || registry_owner != receipt.registry_owner_) return false;
        const auto& range = receipt.range_;
        const auto pin = Find(range.address, range.bytes, registry_owner);
        return pin && pin == receipt.mapping_ && range.physical_owner == pin->view.physical_owner &&
            range.address - pin->view.address == range.physical;
    }


    bool ConfigureSparseExposure(bool enabled) noexcept {
        if (!mappings_.empty()) return false;
        sparse_exposure_ = enabled;
        return true;
    }
    Statistics Stats() const noexcept { return statistics_; }
    bool SparseExposureEnabled() const noexcept { return sparse_exposure_; }
    bool AddNewPrivate(std::uint64_t address, std::uint64_t bytes,
                       std::uint64_t registry_owner, std::size_t page) noexcept {
        if (!address || !bytes || !registry_owner || address > UINT64_MAX - bytes ||
                (page != 4096 && page != 16384) || (address | bytes) % page ||
                next_identity_ == UINT64_MAX) return false;
        auto next = mappings_.lower_bound(address);
        if (next != mappings_.end() && next->first < address + bytes) return false;
        if (next != mappings_.begin()) {
            const auto& p = std::prev(next)->second;
            if (Overlap(address, bytes, p->view.address, p->view.bytes)) return false;
        }
        try {
            mappings_.emplace(address, std::make_shared<Mapping>(Mapping{
                {address, bytes, 0, ++next_identity_, 3, false}, registry_owner}));
            return true;
        } catch (const std::bad_alloc&) { return false; }
    }
    Pin Find(std::uint64_t address, std::uint64_t bytes, std::uint64_t registry_owner) const noexcept {
        if (!bytes || address > UINT64_MAX - bytes) return {};
        const auto next = mappings_.upper_bound(address);
        if (next == mappings_.begin()) return {};
        const auto& p = std::prev(next)->second;
        if (p->admitted && !p->view.host_exposed &&
                p->registry_owner == registry_owner && address >= p->view.address &&
                bytes <= p->view.bytes && address - p->view.address <= p->view.bytes - bytes) {
            for (const auto& [at, count] : p->exposed) if (Overlap(address, bytes, at, count)) return {};
            return p;
        }
        return {};
    }
#if defined(LSX4_PS5_PRIVATE_CP_HOST_WRITES)









    bool HasPrivateBackingForCommandWrite(std::uint64_t address, std::uint64_t bytes,
            std::uint64_t registry_owner) const noexcept {
        if (!address || !bytes || bytes > 65536u || !registry_owner ||
                address > UINT64_MAX - bytes) return false;
        const auto next = mappings_.upper_bound(address);
        if (next == mappings_.begin()) return false;
        const auto& p = std::prev(next)->second;
        return p->admitted && !p->view.host_exposed &&
            p->registry_owner == registry_owner && address >= p->view.address &&
            bytes <= p->view.bytes && address - p->view.address <= p->view.bytes - bytes;
    }
#endif



    bool Expose(std::uint64_t address, std::uint64_t bytes) noexcept {
        if (!bytes || address > UINT64_MAX - bytes) return false;
        bool touched = false;
        auto it = mappings_.lower_bound(address);
        if (it != mappings_.begin()) --it;
        for (; it != mappings_.end() && it->first < address + bytes; ++it) {
            auto& p = it->second;
            if (!Overlap(address, bytes, p->view.address, p->view.bytes)) continue;
            touched = true;
            if (!p->admitted) continue;
            ++statistics_.exposures;
            auto first = std::max(address, p->view.address);
            auto last = std::min(address + bytes, p->view.address + p->view.bytes);
            if (sparse_exposure_) {
                RecordSparseExposure(*p, first, last);
                continue;
            }
            for (auto exposure = p->exposed.begin(); exposure != p->exposed.end();) {
                if (last < exposure->first || first > exposure->first + exposure->second) { ++exposure; continue; }
                first = std::min(first, exposure->first); last = std::max(last, exposure->first + exposure->second);
                exposure = p->exposed.erase(exposure);
            }
            try {
                if (p->exposed.size() >= MaxExposureRanges) {
                    p->admitted = false; ++statistics_.disabled_owners;
                }
                else p->exposed.emplace_back(first, last - first);
            } catch (...) { p->admitted = false; ++statistics_.disabled_owners; }
        }
        return touched;
    }


    bool Exclude(std::uint64_t address, std::uint64_t bytes) noexcept {
        bool touched = false;
        if (!bytes || address > UINT64_MAX - bytes) return false;
        auto it = mappings_.lower_bound(address);
        if (it != mappings_.begin()) --it;
        for (; it != mappings_.end() && it->first < address + bytes; ++it) {
            auto& p = it->second;
            if (!Overlap(address, bytes, p->view.address, p->view.bytes)) continue;
            p->admitted = false; p->view.host_exposed = true; touched = true;
        }
        return touched;
    }
    void Erase(std::uint64_t address, std::uint64_t bytes) noexcept {
        if (!bytes || address > UINT64_MAX - bytes) return;
        auto it = mappings_.lower_bound(address);
        if (it != mappings_.begin()) --it;
        while (it != mappings_.end() && it->first < address + bytes) {
            const auto& p = it->second;
            if (Overlap(address, bytes, p->view.address, p->view.bytes)) it = mappings_.erase(it);
            else ++it;
        }
    }
    void ExcludeAll() noexcept { for (auto& [address, p] : mappings_) { p->admitted = false; p->view.host_exposed = true; } }
    void ClearAfterQuiescence() noexcept {
        mappings_.clear(); sparse_exposure_ = false; statistics_ = {};
    }
    static bool Overlap(std::uint64_t a, std::uint64_t n, std::uint64_t b, std::uint64_t m) noexcept {
        return n && m && a <= UINT64_MAX - n && b <= UINT64_MAX - m && a < b + m && b < a + n;
    }
private:
    void RecordSparseExposure(Mapping& mapping, std::uint64_t first, std::uint64_t last) noexcept {





        using Interval = std::pair<std::uint64_t, std::uint64_t>;
        if (mapping.exposed.size() > MaxExposureRanges) {
            mapping.admitted = false; ++statistics_.disabled_owners; return;
        }
        const auto after = std::upper_bound(mapping.exposed.begin(), mapping.exposed.end(), first,
            [](std::uint64_t address, const Interval& entry) { return address < entry.first; });
        if (after != mapping.exposed.begin()) {
            const auto& covered = *std::prev(after);
            if (last <= covered.first + covered.second) return;
        }
        std::array<Interval, MaxExposureRanges + 1> next{};
        std::copy(mapping.exposed.begin(), mapping.exposed.end(), next.begin());
        auto count = mapping.exposed.size(); next[count++] = {first, last - first};
        std::sort(next.begin(), next.begin() + count);
        std::size_t merged{};
        for (std::size_t i = 0; i < count; ++i) {
            const auto [at, bytes] = next[i];
            if (merged && at <= next[merged - 1].first + next[merged - 1].second) {
                auto& prior = next[merged - 1];
                prior.second = std::max(prior.first + prior.second, at + bytes) - prior.first;
            } else next[merged++] = next[i];
        }
        count = merged;
        if (count > MaxExposureRanges) {
            std::size_t closest{};
            auto gap = next[1].first - next[0].first - next[0].second;
            for (std::size_t i = 1; i + 1 < count; ++i) {
                const auto candidate = next[i + 1].first - next[i].first - next[i].second;
                if (candidate < gap) { closest = i; gap = candidate; }
            }
            next[closest].second = next[closest + 1].first + next[closest + 1].second - next[closest].first;
            for (auto i = closest + 1; i + 1 < count; ++i) next[i] = next[i + 1];
            --count;
            ++statistics_.gap_coalescences;
        }
        try {


            mapping.exposed.reserve(MaxExposureRanges);
            mapping.exposed.assign(next.begin(), next.begin() + count);
        } catch (...) {
            mapping.admitted = false; ++statistics_.disabled_owners;
        }
    }
    std::map<std::uint64_t, Pin> mappings_;
    std::uint64_t next_identity_{};
    Statistics statistics_;
    bool sparse_exposure_{};
};
}
#endif
