// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "gen5_gpu_retile_plan.h"
#include "gen5_publication_scratch.h"
#include "gen5_preserved_ranges.h"
#include <cstring>
#include <list>
#include <memory>
#include <new>
#include <utility>

namespace Lsx4::Ps5Desktop {

struct Gen5PendingRetileCoverage {
    std::vector<Gen5PendingRetileRun> runs;
    std::size_t guest_bytes{}, linear_bytes{};
    bool complete{};
    bool ValidFor(std::size_t size) const {
        if (!size || size != guest_bytes || !linear_bytes || linear_bytes > size ||
            runs.empty() || runs.size() > 16384u) return false;
        std::size_t end{}, covered{};
        for (const auto& run : runs) {
            if (!run.bytes || (run.offset | run.bytes) % 4u || run.offset < end ||
                run.offset > size || run.bytes > size-run.offset) return false;
            end = run.offset+run.bytes;
            covered += run.bytes;
        }
        return covered == linear_bytes && complete == (covered == size);
    }
};




class Gen5PendingRetileCoverageCache {
public:
    std::shared_ptr<const Gen5PendingRetileCoverage> FindCoverage(const Gen5GpuDetilePlan& plan) {
        if (!ValidGeometry(plan)) return {};
        try {
        for (auto it = entries_.begin(); it != entries_.end(); ++it) {
            if (!SamePlan(it->plan, plan)) continue;
            const auto coverage = it->coverage;
            entries_.splice(entries_.begin(), entries_, it);
            return coverage;
        }
        auto coverage = ProveCoverage(plan);
        if (entries_.size() == 16u) entries_.pop_back();
        entries_.push_front({plan, coverage});
        return coverage;
        } catch (const std::bad_alloc&) {
            return {};
        }
    }
    bool CoversWholeGuest(const Gen5GpuDetilePlan& plan) {
        const auto coverage = FindCoverage(plan);
        return coverage && coverage->complete;
    }
    void Clear() { entries_.clear(); }
    std::size_t Count() const { return entries_.size(); }
private:
    struct Entry { Gen5GpuDetilePlan plan; std::shared_ptr<const Gen5PendingRetileCoverage> coverage; };
    std::list<Entry> entries_;
    static bool SamePlan(const Gen5GpuDetilePlan& a, const Gen5GpuDetilePlan& b) {
        return a.width == b.width && a.height == b.height &&
            a.element_bytes == b.element_bytes && a.table_word == b.table_word &&
            a.word_count == b.word_count && a.linear_slice_bytes == b.linear_slice_bytes &&
            a.source_slice_bytes == b.source_slice_bytes && a.depth == b.depth &&
            a.mode == b.mode && a.source_bytes == b.source_bytes &&
            a.linear_bytes == b.linear_bytes && a.tables == b.tables;
    }
    static bool ValidGeometry(const Gen5GpuDetilePlan& p) {
        if ((p.mode != 24u && p.mode != 27u) || !p.width || !p.height || !p.depth ||
            p.width > 16384u || p.height > 16384u || p.depth > 256u ||
            (p.element_bytes != 4u && p.element_bytes != 8u && p.element_bytes != 16u) ||
            !p.source_bytes || p.source_bytes > 128u * 1024u * 1024u ||
            p.source_bytes < p.linear_bytes || p.source_bytes % 4u || p.source_bytes % p.depth ||
            p.tables.size() != std::size_t{p.width} + 2u * p.height + p.depth)
            return false;
        const auto slice = std::uint64_t{p.width} * p.height * p.element_bytes;
        return slice * p.depth == p.linear_bytes &&
            slice == p.linear_slice_bytes && slice <= p.source_slice_bytes &&
            std::uint64_t{p.source_slice_bytes} * p.depth == p.source_bytes &&
            p.word_count == p.linear_bytes / 4u && p.table_word == p.linear_bytes / 4u;
    }
    static std::shared_ptr<const Gen5PendingRetileCoverage> ProveCoverage(const Gen5GpuDetilePlan& p) {


        const auto guest_words = p.source_bytes / 4u;
        std::vector<std::uint64_t> occupied((guest_words + 63u) / 64u);
        for (std::uint32_t word = 0; word < p.word_count; ++word) {
            const auto byte = std::uint64_t{word} * 4u;
            const auto z = byte / p.linear_slice_bytes;
            const auto local = byte % p.linear_slice_bytes;
            const auto pixel = local / p.element_bytes;
            const auto x = pixel % p.width, y = pixel / p.width;
            const auto address = z * p.source_slice_bytes +
                std::uint64_t{p.tables[x] ^ p.tables[p.width + y] ^
                    p.tables[p.width + 2u * p.height + z]} +
                p.tables[p.width + p.height + y] + local % p.element_bytes;
            if (address % 4u || address > p.source_bytes - 4u) return {};
            const auto destination = address / 4u;
            auto& bits = occupied[destination / 64u];
            const auto mask = UINT64_C(1) << (destination % 64u);
            if (bits & mask) return {};
            bits |= mask;
        }
        auto coverage = std::make_shared<Gen5PendingRetileCoverage>();
        coverage->guest_bytes = p.source_bytes;
        coverage->linear_bytes = p.linear_bytes;
        coverage->complete = p.source_bytes == p.linear_bytes;


        for (std::size_t word = 0; word < guest_words;) {
            if (!(occupied[word/64u] & (UINT64_C(1) << (word%64u)))) { ++word; continue; }
            const auto first = word++;
            while (word < guest_words && (occupied[word/64u] & (UINT64_C(1) << (word%64u)))) ++word;
            if (coverage->runs.size() == 16384u) return {};
            coverage->runs.push_back({first*4u, (word-first)*4u});
        }
        return coverage->ValidFor(p.source_bytes) ? coverage : nullptr;
    }
};

struct Gen5PendingRetileCandidate {
    std::span<const std::uint8_t> bytes;
    bool retired{};
    std::shared_ptr<const Gen5PendingRetileCoverage> coverage;
};
struct Gen5PendingRetileVerification {
    unsigned remaining{16u};
    bool disabled{};
};





template<class Read, class CpuTransform, class Write>
bool Gen5PublishFreshPendingRetiledBytes(Gen5SnapshotScratch& scratch,
        std::size_t size, bool reuse, bool publication_retired,
        const Gen5PendingRetileCandidate& candidate,
        Gen5PendingRetileVerification& verification,
        Read&& read, CpuTransform&& cpu_transform, Write&& write,
        bool* used_gpu_out = nullptr) {
    if (used_gpu_out) *used_gpu_out = false;
    if (!publication_retired) return false;
    bool use_gpu = false, selected_gpu = false;
    const bool published = Gen5PublishFreshRetiledBytes(scratch, size, reuse,
        std::forward<Read>(read), [&](std::span<std::uint8_t> fresh) {
            const bool available = !verification.disabled && candidate.retired &&
                candidate.coverage && candidate.coverage->ValidFor(size) &&
                candidate.bytes.data() && candidate.bytes.size() == size;
            if (!available) return cpu_transform(fresh);
            const auto merge = [&] {
                for (const auto& run : candidate.coverage->runs)
                    std::memcpy(fresh.data()+run.offset, candidate.bytes.data()+run.offset, run.bytes);
            };
            if (verification.remaining) {
                std::vector<std::uint8_t> oracle;
                try { oracle.assign(fresh.begin(), fresh.end()); }
                catch (const std::bad_alloc&) { return cpu_transform(fresh); }
                if (!cpu_transform(std::span<std::uint8_t>{oracle})) return false;
                merge();
                --verification.remaining;
                if (std::memcmp(fresh.data(), oracle.data(), size) != 0) {
                    std::memcpy(fresh.data(), oracle.data(), size);
                    verification.disabled = true;
                    return true;
                }
                selected_gpu = true;
                return true;
            }
            if (candidate.coverage->complete) use_gpu = true;
            else merge();
            selected_gpu = true;
            return true;
        }, [&](std::span<const std::uint8_t> cpu) {
            return write(use_gpu ? candidate.bytes : cpu);
        });
    if (used_gpu_out) *used_gpu_out = published && selected_gpu;
    return published;
}

}
