// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_memory_content_proof.h"
#include <algorithm>
#include <array>
#include <atomic>
#include <cstdint>
#include <cstring>
#include <memory>
#include <optional>
#include <span>
#include <vector>

namespace Lsx4::Ps5Desktop {













class AmmImmutablePageWatch {
public:
    struct View { std::uint64_t address{}, bytes{}, physical{}; std::uint32_t protection{}; };
    using Protect = bool (*)(void*, std::uint64_t, std::size_t, std::uint32_t) noexcept;
    static constexpr std::uint32_t Read = 1, Write = 2, Execute = 4;
    static constexpr std::size_t MaxViews = 4096;
    enum class ExposureReason : std::uint8_t {
        Unknown, RetiredMapping, GpuOutput, PhysicalWrite, FexBorrowedPointer, FexEntryStack
    };



    static constexpr std::uint64_t MaxPhysicalBytes = UINT64_C(32) << 30;
    struct Statistics {
        std::atomic<std::uint64_t> certified{}, certified_bytes{}, armed_pages{},
            invalidated_pages{}, faults{}, fallbacks{}, comparisons{};
        std::atomic<std::uint64_t> initial_exclusions{}, refused_excluded{},
            refused_dirty{}, refused_execute{}, refused_protection{}, refused_unmapped{};
        std::array<std::atomic<std::uint64_t>, 6> exclusion_origins{};
    } stats;
    struct RegionStatistics {
        std::atomic<std::uint64_t> requests{}, hits{}, skipped_bytes{}, compared_bytes{}, invalidations{};
        std::atomic<std::uint64_t> clean_epoch_hits{}, clean_epoch_pages{};
    } region_stats;
private:
    enum State : std::uint8_t { Unseen, Arming, Protected, Excluded, Dirty };
    static_assert(std::atomic<std::uint8_t>::is_always_lock_free);
    static_assert(std::atomic<std::uint64_t>::is_always_lock_free);
    static_assert(std::atomic<const std::vector<View>*>::is_always_lock_free);
    std::unique_ptr<std::atomic<std::uint8_t>[]> pages_;
    std::size_t page_size_{}, page_count_{};
    std::uint64_t session_{};
    Protect protect_{};
    void* context_{};
    std::atomic<bool> enabled_{};
    std::atomic<bool> initial_arming_allowed_{true};
    bool initial_arming_deferred_{};
    std::unique_ptr<std::vector<View>> views_owner_;
    std::atomic<const std::vector<View>*> views_{};
    std::atomic<std::uint64_t> readers_{};

    static bool Span(std::uint64_t address, std::uint64_t size) noexcept {
        return size && address <= UINT64_MAX - size;
    }
    const View* Cover(const std::vector<View>& views, std::uint64_t address,
                      std::size_t size) const noexcept {
        if (!Span(address, size)) return nullptr;
        for (const auto& v : views)
            if (address >= v.address && address - v.address <= v.bytes &&
                    size <= v.bytes - (address - v.address)) return &v;
        return nullptr;
    }
    bool RestorePage(const std::vector<View>& views, std::uint64_t physical) noexcept {
        bool ok = true;
        for (const auto& v : views) {
            if (!(v.protection & Write) || physical < v.physical ||
                    physical - v.physical >= v.bytes) continue;
            ok = protect_(context_, v.address + physical - v.physical,
                          page_size_, v.protection) && ok;
        }
        return ok;
    }
    bool InvalidatePage(const std::vector<View>& views, std::size_t page,
                        ExposureReason reason = ExposureReason::Unknown) noexcept {
        auto prior = pages_[page].load(std::memory_order_acquire);
        for (;;) {
            const auto next = prior == Unseen || prior == Excluded ? Excluded : Dirty;
            if (pages_[page].compare_exchange_weak(prior, next,
                    std::memory_order_acq_rel, std::memory_order_acquire)) break;
        }
        if (prior == Arming || prior == Protected) ++stats.invalidated_pages;
        if (prior == Unseen) {
            ++stats.initial_exclusions;
            const auto origin = static_cast<unsigned>(reason);
            ++stats.exclusion_origins[origin < stats.exclusion_origins.size() ? origin : 0u];
        }
        return prior == Unseen || prior == Excluded || RestorePage(views, page * page_size_);
    }
    bool ArmPage(const std::vector<View>& views, std::size_t page) noexcept {



        if (!initial_arming_allowed_.load(std::memory_order_acquire)) return false;
        std::uint8_t expected = Unseen;
        if (!pages_[page].compare_exchange_strong(expected, Arming,
                std::memory_order_acq_rel)) {
            if (expected == Excluded) ++stats.refused_excluded;
            if (expected == Dirty) ++stats.refused_dirty;
            return expected == Protected;
        }
        const auto physical = page * page_size_;
        bool covered = false, ok = true;
        for (const auto& v : views) {
            if (physical < v.physical || physical - v.physical >= v.bytes) continue;
            covered = true;

            if (v.protection & Execute) { ++stats.refused_execute; ok = false; break; }
            if ((v.protection & Write) && !protect_(context_,
                    v.address + physical - v.physical, page_size_, v.protection & ~Write)) {
                ++stats.refused_protection; ok = false; break;
            }
        }
        expected = Arming;
        if (!covered) ++stats.refused_unmapped;
        if (covered && ok && pages_[page].compare_exchange_strong(expected, Protected,
                std::memory_order_acq_rel)) { ++stats.armed_pages; return true; }


        (void)InvalidatePage(views, page);
        return false;
    }
    bool Clean(std::size_t first, std::size_t last) const noexcept {
        for (auto p = first; p <= last; ++p)
            if (pages_[p].load(std::memory_order_acquire) != Protected) return false;
        return true;
    }
    void Publish(std::unique_ptr<std::vector<View>> next) noexcept {


        auto old = std::move(views_owner_);
        views_owner_ = std::move(next);
        views_.store(views_owner_.get(), std::memory_order_seq_cst);
        while (readers_.load(std::memory_order_seq_cst) != 0) {}
    }
public:
    AmmImmutablePageWatch() = default;
    AmmImmutablePageWatch(const AmmImmutablePageWatch&) = delete;
    ~AmmImmutablePageWatch() { Disable(); }
    bool Enabled() const noexcept { return enabled_.load(std::memory_order_acquire); }
    bool InitialArmingAllowed() const noexcept {
        return initial_arming_allowed_.load(std::memory_order_acquire);
    }
    bool InitialArmingWasDeferred() const noexcept {
        return Enabled() && initial_arming_deferred_;
    }
    void AllowInitialArming() noexcept {
        initial_arming_allowed_.store(true, std::memory_order_release);
    }
    bool NeedsRestore() const noexcept { return !Enabled() && views_.load() != nullptr; }
    bool OverlapsVirtual(std::uint64_t address, std::uint64_t size) const noexcept {
        const auto* views = views_.load();
        if (!views || !Span(address, size)) return false;
        for (const auto& v : *views)
            if (address < v.address + v.bytes && v.address < address + size) return true;
        return false;
    }




    bool Enable(std::uint64_t physical_bytes, std::size_t page_size,
                Protect protect, void* context, bool initial_arming = true) noexcept {
        if (pages_ || !protect || !physical_bytes || physical_bytes > MaxPhysicalBytes ||
                (page_size != 4096 && page_size != 16384) || physical_bytes % page_size) return false;
        try {
            auto pages = std::make_unique<std::atomic<std::uint8_t>[]>(physical_bytes / page_size);
            auto views = std::make_unique<std::vector<View>>();
            pages_ = std::move(pages); page_count_ = physical_bytes / page_size; page_size_ = page_size;
            protect_ = protect; context_ = context; session_ = 1;
            initial_arming_allowed_.store(initial_arming, std::memory_order_release);
            initial_arming_deferred_ = !initial_arming;
            Publish(std::move(views)); enabled_.store(true, std::memory_order_release);
            return true;
        } catch (...) { return false; }
    }



    bool ExposePhysical(std::uint64_t physical, std::uint64_t size,
                        ExposureReason reason = ExposureReason::PhysicalWrite) noexcept {
        if (!views_.load()) return true;
        if (!Span(physical, size) || physical + size > page_count_ * page_size_) return false;
        const auto* views = views_.load();
        bool ok = true;
        for (auto p = physical / page_size_; p <= (physical + size - 1) / page_size_; ++p)
            ok = InvalidatePage(*views, p, reason) && ok;
        return ok;
    }



    bool BeforeNewAlias(std::uint64_t physical, std::uint64_t size) noexcept {
        if (!views_.load()) return true;
        if (!Span(physical, size) || physical + size > page_count_ * page_size_) return false;
        const auto* views = views_.load();
        bool ok = true;
        for (auto p = physical / page_size_; p <= (physical + size - 1) / page_size_; ++p) {
            const auto state = pages_[p].load(std::memory_order_acquire);
            if (state == Arming || state == Protected || state == Dirty)
                ok = InvalidatePage(*views, p) && ok;
        }
        return ok;
    }




    bool ExposeVirtual(std::uint64_t address, std::uint64_t size,
                       ExposureReason reason = ExposureReason::Unknown) noexcept {
        if (!views_.load() || !Span(address, size)) return true;
        bool ok = true;
        for (const auto& v : *views_.load()) {
            const auto begin = address > v.address ? address : v.address;
            const auto end = address + size < v.address + v.bytes ? address + size : v.address + v.bytes;
            if (begin < end) ok = ExposePhysical(v.physical + begin - v.address, end - begin, reason) && ok;
        }
        return ok;
    }




    bool BeforeSynchronousWriteVirtual(std::uint64_t address, std::uint64_t size) noexcept {
        if (!Span(address, size)) return false;
        const auto* views = views_.load();
        if (!views) return true;
        bool ok = true;
        for (const auto& v : *views) {
            const auto begin = std::max(address, v.address);
            const auto end = std::min(address + size, v.address + v.bytes);
            if (begin < end)
                ok = BeforeNewAlias(v.physical + begin - v.address, end - begin) && ok;
        }
        return ok;
    }





    bool RelinquishVirtual(std::uint64_t address, std::uint64_t size) noexcept {
        if (!Span(address, size)) return false;
        if (!ExposeVirtual(address, size, ExposureReason::GpuOutput)) return false;
        const auto* views = views_.load(std::memory_order_seq_cst);
        if (!views) return true;
        for (const auto& v : *views) {
            const auto begin = std::max(address, v.address);
            const auto end = std::min(address + size, v.address + v.bytes);
            if (begin >= end) continue;
            const auto first = (v.physical + begin - v.address) / page_size_;
            const auto last = (v.physical + end - v.address - 1) / page_size_;
            for (auto p = first; p <= last; ++p)
                pages_[p].store(Excluded, std::memory_order_seq_cst);
        }


        while (readers_.load(std::memory_order_seq_cst) != 0) {}
        return true;
    }


    bool ReplaceViews(std::span<const View> views) noexcept {
        if (!Enabled()) return Disable();
        try {
            if (views.size() > MaxViews) return false;
            for (std::size_t i = 0; i < views.size(); ++i) {
                const auto& v = views[i];
                if (!Span(v.address, v.bytes) || (v.address | v.bytes | v.physical) % page_size_ ||
                        v.physical >= page_count_ * page_size_ ||
                        v.bytes > page_count_ * page_size_ - v.physical || (v.protection & ~7u)) return false;
                for (std::size_t j = 0; j < i; ++j)
                    if (v.address < views[j].address + views[j].bytes &&
                            views[j].address < v.address + v.bytes) return false;
            }
            Publish(std::make_unique<std::vector<View>>(views.begin(), views.end()));
            return true;
        } catch (...) { return false; }
    }
    bool Disable() noexcept {
        enabled_.store(false, std::memory_order_release);
        const auto* views = views_.load();
        bool restored = true;
        if (views) for (std::size_t p = 0; p < page_count_; ++p) {
            const auto state = pages_[p].load(std::memory_order_acquire);
            if (state == Arming || state == Protected || state == Dirty)
                restored = InvalidatePage(*views, p) && restored;
        }


        if (restored) Publish({});
        return restored;
    }

    bool HandleWriteFault(std::uint64_t address) noexcept {
        readers_.fetch_add(1, std::memory_order_seq_cst);
        const auto* views = views_.load(std::memory_order_seq_cst);
        bool handled = false;
        if (views && page_size_) {
            const auto* v = Cover(*views, address, 1);
            if (v && (v->protection & Write)) {
                const auto p = (v->physical + address - v->address) / page_size_;
                const auto state = pages_[p].load(std::memory_order_acquire);
                if (state == Arming || state == Protected || state == Dirty) {
                    handled = InvalidatePage(*views, p);
                    if (handled) ++stats.faults;
                }
            }
        }
        readers_.fetch_sub(1, std::memory_order_seq_cst);
        return handled;
    }



    std::optional<bool> Compare(std::uint64_t address, std::span<const std::uint8_t> expected,
                                Gen5MemoryContentProof& proof) noexcept {
        if (!Enabled() || expected.empty() || !expected.data()) return std::nullopt;
        const auto* views = views_.load();
        const auto* v = Cover(*views, address, expected.size());
        if (!v || !(v->protection & Read) || (v->protection & Execute)) return std::nullopt;
        const auto physical = v->physical + address - v->address;
        const auto first = physical / page_size_, last = (physical + expected.size() - 1) / page_size_;
        if (proof.session == session_ && proof.address == address && proof.physical == physical &&
                proof.size == expected.size() && proof.expected == expected.data() && Clean(first, last)) {
            ++stats.certified; stats.certified_bytes.fetch_add(expected.size()); return true;
        }
        proof = {};
        for (auto p = first; p <= last; ++p) if (!ArmPage(*views, p)) {
            ++stats.fallbacks; return std::nullopt;
        }
        ++stats.comparisons;
        const bool equal = std::memcmp(reinterpret_cast<const void*>(address), expected.data(), expected.size()) == 0;
        if (equal && Clean(first, last)) proof = {session_, address, physical, expected.size(), expected.data()};
        return equal;
    }





    template<class ExactCompare>
    std::optional<bool> CompareRegions(std::uint64_t address,
            std::span<const std::uint8_t> expected, Gen5MemoryContentProof& proof,
            ExactCompare&& compare, bool clean_epoch = false, bool protected_only = false) noexcept {
        ++region_stats.requests;
        if (!Enabled() || expected.empty() || !expected.data()) return std::nullopt;
        const auto* views = views_.load();
        const auto* v = Cover(*views, address, expected.size());
        if (!v || !(v->protection & Read) || (v->protection & Execute)) {
            proof = {};
            return std::nullopt;
        }
        const auto physical = v->physical + address - v->address;
        const auto first = physical / page_size_, last = (physical + expected.size() - 1) / page_size_;
        const bool retained = !proof.gpu_gate && proof.session == session_ &&
            proof.address == address && proof.physical == physical &&
            proof.size == expected.size() && proof.expected == expected.data();
        if (!retained) {
            proof = {};
            bool settled = true, all_clean = true;
            for (auto page = first; page <= last; ++page) {
                all_clean = ArmPage(*views, page) && all_clean;
                const auto state = pages_[page].load(std::memory_order_acquire);
                settled = settled && state != Unseen && state != Arming;
            }
            if (!all_clean) ++stats.fallbacks;
            if (protected_only && !all_clean) return std::nullopt;
            ++stats.comparisons;
            region_stats.compared_bytes.fetch_add(expected.size());
            const bool equal = compare(address, expected);
            if (equal && settled) {
                proof = {session_, address, physical, expected.size(), expected.data()};



                if (clean_epoch && all_clean) {
                    const auto epoch = stats.invalidated_pages.load(std::memory_order_acquire);
                    if (Clean(first, last) && readers_.load(std::memory_order_seq_cst) == 0 &&
                            stats.invalidated_pages.load(std::memory_order_acquire) == epoch) {
                        proof.cpu_clean_epoch = epoch;
                        proof.cpu_all_protected = true;
                    }
                }
            }
            return equal;
        }
        const auto invalidated = stats.invalidated_pages.load(std::memory_order_acquire);







        if (clean_epoch && proof.cpu_all_protected && proof.cpu_clean_epoch == invalidated &&
                readers_.load(std::memory_order_seq_cst) == 0 &&
                stats.invalidated_pages.load(std::memory_order_acquire) == invalidated) {
            ++region_stats.clean_epoch_hits;
            region_stats.clean_epoch_pages.fetch_add(last - first + 1u);
            ++region_stats.hits;
            region_stats.skipped_bytes.fetch_add(expected.size());
            ++stats.certified;
            stats.certified_bytes.fetch_add(expected.size());
            return true;
        }
        proof.cpu_all_protected = false;
        std::size_t skipped = 0;
        for (auto page = first; page <= last;) {
            const auto state = pages_[page].load(std::memory_order_acquire);
            if (state == Unseen || state == Arming) {
                proof = {};
                return std::nullopt;
            }
            const auto run_first = page++;
            const bool clean = state == Protected;
            while (page <= last) {
                const auto next = pages_[page].load(std::memory_order_acquire);
                if (next == Unseen || next == Arming || (next == Protected) != clean) break;
                ++page;
            }
            const auto begin = std::max(physical, run_first * page_size_) - physical;
            const auto end = std::min(physical + expected.size(), page * page_size_) - physical;
            const auto bytes = static_cast<std::size_t>(end - begin);
            if (clean) skipped += bytes;
            else {
                if (protected_only) { proof = {}; return std::nullopt; }
                region_stats.compared_bytes.fetch_add(bytes);
                if (!compare(address + begin, expected.subspan(begin, bytes))) {
                    proof = {};
                    return false;
                }
            }
        }


        if (stats.invalidated_pages.load(std::memory_order_acquire) != invalidated) {
            ++region_stats.invalidations;
            proof = {};
            return std::nullopt;
        }
        if (skipped) {
            ++region_stats.hits;
            region_stats.skipped_bytes.fetch_add(skipped);
            if (skipped == expected.size()) {
                ++stats.certified;
                stats.certified_bytes.fetch_add(skipped);
                if (clean_epoch && readers_.load(std::memory_order_seq_cst) == 0 &&
                        stats.invalidated_pages.load(std::memory_order_acquire) == invalidated) {
                    proof.cpu_clean_epoch = invalidated;
                    proof.cpu_all_protected = true;
                }
            }
        }
        return true;
    }
};
}
#endif
