// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(__ANDROID__)
#include <android/log.h>
#endif
#include <cstdio>
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_gpu_output_authority.h"
#include <algorithm>
#include <memory>
#include <thread>
#include <type_traits>

namespace Lsx4::Ps5Desktop {









template<class Mailbox, std::size_t Capacity = 64>
class Gen5GpuOutputCoordinator {
public:
    using Gate = Gen5GpuOutputAuthority;
    using Phase = Gate::Phase;
    struct Job {
        virtual ~Job() = default;
        virtual std::size_t OwnedBytes() const noexcept = 0;
        virtual bool Publish(Gate&) noexcept = 0;
        virtual const void* ReplacementFamily() const noexcept { return nullptr; }
        virtual bool FullySupersedes(const Job&) const noexcept { return false; }




        virtual bool FullySupersedesQueued(const Job&) const noexcept { return false; }
        virtual bool RetainsGpuVersionOnCpuRead() const noexcept { return false; }
        virtual void TrimCanonicalReadStorage() noexcept {}
        virtual int Describe(char* out, std::size_t size) const noexcept { return out && size ? std::snprintf(out, size, "job") : 0; }
    };
    struct Ticket {
        Gate* gate{};
        std::uint64_t version{};
        explicit operator bool() const noexcept { return gate != nullptr; }
    };
private:
    struct Slot {
        Gate gate;
        std::atomic<bool> busy{};
        std::shared_ptr<Job> job;
        std::size_t bytes{};
        std::uint64_t version{};
        std::uint64_t sequence{};
    };





    static constexpr std::size_t MaxTopologyRecords = 2048;
    static_assert(Capacity && Capacity <= MaxTopologyRecords);
    struct TopologyStorage {
        std::array<Slot,Capacity> original;
        std::unique_ptr<Slot[]> history;
        std::size_t count = Capacity;



        std::atomic<std::size_t> published{};
        Slot& operator[](std::size_t i) noexcept {
            return i < Capacity ? original[i] : history[i-Capacity];
        }
        const Slot& operator[](std::size_t i) const noexcept {
            return i < Capacity ? original[i] : history[i-Capacity];
        }
        template<bool Const> struct Iterator {
            using Storage = std::conditional_t<Const,const TopologyStorage,TopologyStorage>;
            Storage* owner{}; std::size_t index{};
            auto& operator*() const noexcept { return (*owner)[index]; }
            Iterator& operator++() noexcept { ++index; return *this; }
            bool operator!=(const Iterator& other) const noexcept { return index != other.index; }
        };
        auto begin() noexcept { return Iterator<false>{this,0}; }
        auto end() noexcept { return Iterator<false>{this,Published()}; }
        auto begin() const noexcept { return Iterator<true>{this,0}; }
        auto end() const noexcept { return Iterator<true>{this,Published()}; }
        std::size_t size() const noexcept { return count; }
        std::size_t Published() const noexcept { return published.load(std::memory_order_seq_cst); }
        void PublishNext() noexcept { published.fetch_add(1,std::memory_order_seq_cst); }
        void ResetPublishedAfterGuestQuiescence() noexcept { published.store(0,std::memory_order_seq_cst); }
        std::size_t ExtraBytes() const noexcept { return (count-Capacity)*sizeof(Slot); }
        bool Configure(std::size_t records) noexcept {
            if (records < Capacity || records > MaxTopologyRecords) return false;
            if (records == count) return true;
            try {
                auto next = records == Capacity ? nullptr : std::make_unique<Slot[]>(records-Capacity);
                history = std::move(next); count = records; return true;
            } catch (...) { return false; }
        }
    };
    std::size_t LiveJobs() const noexcept {
        std::size_t jobs{};
        for (const auto& slot : slots_) jobs += bool(slot.job);
        return jobs;
    }
public:
    Gen5GpuOutputCoordinator() = default;
    Gen5GpuOutputCoordinator(const Gen5GpuOutputCoordinator&) = delete;


    bool Start(void* context, typename Mailbox::Protect protect, std::size_t budget) noexcept {
        if (worker_.joinable() || budget <= slots_.ExtraBytes() || owned_bytes_) return false;
        for (const auto& slot : slots_) if (slot.gate.State() != Phase::Empty) return false;
        if (!mailbox_.Open(context, protect)) return false;


        budget_ = budget - slots_.ExtraBytes(); failed_ = false; stopping_ = false;
        try { worker_ = std::thread([this] { Run(); }); return true; }
        catch (...) { mailbox_.CloseAfterGuestQuiescence(); return false; }
    }

    bool ConfigureCpuReadResidency(bool enabled) noexcept {
        if (worker_.joinable() || owned_bytes_) return false;
        for (const auto& slot : slots_) if (slot.gate.State() != Phase::Empty) return false;
        cpu_read_residency_ = enabled;
        return true;
    }
    bool ConfigureExactInheritedCanonicalHandoff(bool enabled) noexcept {
        if (worker_.joinable() || owned_bytes_) return false;
        for (const auto& slot : slots_)
            if (slot.gate.State() != Phase::Empty || slot.job || slot.busy.load()) return false;
        exact_inherited_canonical_handoff_ = enabled;
        return true;
    }
    std::uint64_t ExactInheritedCanonicalHandoffs() const noexcept {
        return exact_inherited_canonical_handoffs_;
    }
    bool ExactInheritedCanonicalHandoffEnabled() const noexcept {
        return exact_inherited_canonical_handoff_;
    }



    bool ConfigureTopologyHistory(std::size_t records) noexcept {
        if (worker_.joinable() || owned_bytes_) return false;
        for (const auto& slot : slots_) if (slot.gate.State() != Phase::Empty || slot.job || slot.busy.load()) return false;
        return slots_.Configure(records);
    }
    struct TopologyStatistics {
        std::size_t capacity{}, used{}, live_jobs{}, metadata_bytes{}, live_job_limit{};
        std::uint64_t cold_read_releases{};
        std::size_t published_records{};
        std::uint64_t canonical_topology_releases{};
    };
    TopologyStatistics TopologyStats() const noexcept {
        std::size_t used{};
        for (const auto& slot : slots_) used += slot.gate.State() != Phase::Empty;
        return {slots_.size(),used,LiveJobs(),slots_.ExtraBytes(),Capacity,cold_read_releases_,
            slots_.Published(),canonical_topology_releases_};
    }
    enum class BatchRefusal : std::size_t { None, Arguments, JobBudget, LiveJobs,
        OverlapOrFamily, TopologyHistory };
    BatchRefusal LastBatchRefusal() const noexcept { return last_batch_refusal_; }

    std::array<std::uint64_t,3> CanonicalHandoffCoverage() const noexcept {
        return {slots_.Published(),canonical_topology_releases_,cold_read_releases_};
    }




    std::size_t AvailableBytesForBatch() noexcept {
        if (!worker_.joinable() || stopping_ || failed_) return 0;
        ReclaimReleased();
        if (relief_) RelieveBudget();
        return owned_bytes_ <= budget_ ? budget_ - owned_bytes_ : 0;
    }

    void EnableBudgetRelief(bool enabled) noexcept { relief_ = enabled; }
    std::uint64_t ReliefRequests() const noexcept { return relief_requests_; }
    enum class ImagePressureResult { NoWork, Published, Failed };






    ImagePressureResult PublishOldestRetainedForImagePressure() noexcept {
        if(failed_)return ImagePressureResult::Failed;
        if(!cpu_read_residency_ || !worker_.joinable() || stopping_)return ImagePressureResult::NoWork;
        ReclaimReleased();
        Slot* oldest{};
        for(auto& slot:slots_) {
            const auto phase=slot.gate.State();
            if(slot.job && slot.job->RetainsGpuVersionOnCpuRead() &&
                    (phase==Phase::GpuOwned || phase==Phase::PublishRequested || phase==Phase::Publishing) &&
                    (!oldest || slot.sequence<oldest->sequence)) oldest=&slot;
        }
        if(!oldest)return ImagePressureResult::NoWork;
        if(!oldest->gate.RequestPublication()) {
            failed_=true;
            bool idle=false;
            if(oldest->busy.compare_exchange_strong(idle,true)) {
                (void)oldest->gate.FailUnpublished();oldest->busy=false;
            }
            return ImagePressureResult::Failed;
        }
        if(!oldest->gate.AwaitRetainedReadPublication())
            return failed_ || oldest->gate.State()==Phase::Failed
                ?ImagePressureResult::Failed:ImagePressureResult::NoWork;


        while(oldest->busy.load(std::memory_order_acquire))std::this_thread::yield();
        ReclaimReleased();++image_pressure_publications_;
        return ImagePressureResult::Published;
    }
    std::uint64_t ImagePressurePublications()const noexcept{return image_pressure_publications_;}
    struct BatchRequest {
        Gate::Range range;
        std::span<const Gate::View> inventory;
        std::size_t page{};
        std::shared_ptr<Job> job;


        bool inherits_gpu_input{};
        struct InheritedDependency {
            Ticket ticket;
            Gate::Range range;
            std::uint64_t mapping_owner{};


            const void* mapping_identity{};
        } inherited{};
        std::uint64_t mapping_owner{};
        const void* mapping_identity{};
    };




    bool CanPrepareQueuedBatch(std::span<const BatchRequest> requests) noexcept {
        last_batch_refusal_ = BatchRefusal::None;
        const auto refuse = [&](BatchRefusal reason) { last_batch_refusal_ = reason; return false; };
        auto available = AvailableBytesForBatch();
        if (requests.empty() || requests.size() > Capacity) return refuse(BatchRefusal::Arguments);
        std::array<bool,MaxTopologyRecords> selected{};
        std::array<bool,MaxTopologyRecords> release_canonical{};
        const bool has_inherited = std::any_of(requests.begin(),requests.end(),
            [](const auto& r){return r.inherits_gpu_input;});
        const bool exact_inherited = has_inherited && exact_inherited_canonical_handoff_ &&
            std::all_of(requests.begin(),requests.end(),[&](const auto& r) {
                return !r.inherits_gpu_input || ExactInheritedDependencyCurrent(r);
            });
        const bool can_release_canonical = cpu_read_residency_ && slots_.size()!=Capacity &&
            (!has_inherited || exact_inherited);
        const auto live_jobs = LiveJobs();
        if (live_jobs > Capacity) return refuse(BatchRefusal::LiveJobs);
        std::size_t added_jobs{};
        for (const auto& request : requests) {
            if (!Gate::CanArmTopology(request.range,request.inventory,request.page))
                return refuse(BatchRefusal::Arguments);


            for (const auto& earlier : requests.first(&request-requests.data()))
                if ((earlier.range.physical_owner==request.range.physical_owner &&
                        Overlaps(earlier.range.physical,earlier.range.bytes,request.range.physical,request.range.bytes)) ||
                        Overlaps(earlier.range.address,earlier.range.bytes,request.range.address,request.range.bytes))
                    return refuse(BatchRefusal::OverlapOrFamily);
            if (!request.job || !request.job->OwnedBytes() || request.job->OwnedBytes() > available)
                return refuse(BatchRefusal::JobBudget);
            available -= request.job->OwnedBytes();
            std::size_t chosen = slots_.size();
            for (std::size_t i=0; i<slots_.Published(); ++i) {
                const auto& slot = slots_[i]; const auto phase = slot.gate.State();
                if (phase == Phase::Empty || phase == Phase::Released || phase == Phase::Revoked) continue;
                const auto& old = slot.gate.PhysicalRange();
                if (old.physical_owner != request.range.physical_owner ||
                        !Overlaps(old.physical,old.bytes,request.range.physical,request.range.bytes)) continue;
                if ((phase != Phase::GpuOwned && !(cpu_read_residency_ && phase == Phase::CpuReadable)) ||
                        old != request.range || selected[i] || slot.busy.load() ||
                        !slot.job || !request.job->FullySupersedesQueued(*slot.job) ||
                        !slot.gate.MatchesReplacementTopology(request.range,request.inventory,request.page))
                {



                    if (!can_release_canonical || phase!=Phase::CpuReadable) {
#if defined(__ANDROID__)
                        static unsigned described{};
                        if (described < 12u && phase == Phase::GpuOwned && old == request.range && slot.job &&
                                !request.job->FullySupersedesQueued(*slot.job)) {
                            ++described;
                            char a[160]{}, b[160]{};
                            request.job->Describe(a, sizeof(a)); slot.job->Describe(b, sizeof(b));
                            __android_log_print(ANDROID_LOG_INFO, "LSX4-PS5-GFX",
                                "claude-supersede-refused new={%s} old={%s} busy=%u selected=%u", a, b,
                                unsigned(slot.busy.load()), unsigned(selected[i]));
                        }
#endif
                        return refuse(BatchRefusal::OverlapOrFamily);
                    }
                    if (exact_inherited && !ExactInheritedInputsDisjoint(slot, requests))
                        return refuse(BatchRefusal::OverlapOrFamily);
                    release_canonical[i]=true;
                    continue;
                }
                chosen = i;
            }
            if (chosen == slots_.size()) for (std::size_t i=0; i<slots_.size(); ++i) {
                if (i>=slots_.Published()) {
                    if (!selected[i]) { chosen=i; ++added_jobs; break; }
                    continue;
                }
                const auto& slot = slots_[i]; const auto phase = slot.gate.State();
                if (!selected[i] && !slot.busy.load() && !slot.job &&
                        (phase == Phase::Empty || (phase == Phase::Released && slot.gate.PhysicalRange() == request.range))) {
                    ++added_jobs;
                    chosen = i; break;
                }
            }
            if (chosen == slots_.size()) return refuse(BatchRefusal::TopologyHistory);
            selected[chosen] = true;
        }





        if (added_jobs > Capacity-live_jobs) {
            if (RelieveColdReadJobPressure(requests,added_jobs)) return CanPrepareQueuedBatch(requests);
            return refuse(BatchRefusal::LiveJobs);
        }
        bool transitioned=false;
        for (std::size_t i=0;i<slots_.Published();++i) if (release_canonical[i]) {


            if (exact_inherited && !ExactInheritedInputsDisjoint(slots_[i], requests))
                return refuse(BatchRefusal::OverlapOrFamily);
            if (!ReleaseCanonicalSlot(slots_[i])) return false;
            ++canonical_topology_releases_; transitioned=true;
            if (exact_inherited) ++exact_inherited_canonical_handoffs_;
        }


        if (transitioned) return CanPrepareQueuedBatch(requests);
        return true;
    }



    Ticket Prepare(Gate::Range range, std::span<const Gate::View> inventory,
                   std::size_t page, std::shared_ptr<Job> job) noexcept {
        if (!worker_.joinable() || stopping_ || failed_ || !job ||
                !Gate::CanArmTopology(range,inventory,page)) return {};
        ReclaimReleased();
        const auto bytes = job->OwnedBytes();
        if (!bytes || bytes > budget_ || owned_bytes_ > budget_ - bytes) return {};




        for (auto& slot : slots_) {
          bool waited_for_read{};
          for (;;) {
            const auto old_phase = slot.gate.State();
            if (slot.gate.PhysicalRange() != range) break;
            const bool queued_read_owner = cpu_read_residency_ && slot.job &&
                job->FullySupersedesQueued(*slot.job) &&
                slot.gate.MatchesReplacementTopology(range,inventory,page);




            if (queued_read_owner && (old_phase==Phase::PublishRequested || old_phase==Phase::Publishing)) {
                waited_for_read=true;
                if (!slot.gate.AwaitRetainedReadPublication()) return {};
                continue;
            }
            if (old_phase != Phase::GpuOwned && !(cpu_read_residency_ && old_phase == Phase::CpuReadable)) {
                if (waited_for_read) return {};
                break;
            }
            bool idle = false;
            if (!slot.busy.compare_exchange_strong(idle, true)) {


                if (queued_read_owner) { std::this_thread::yield(); continue; }
                return {};
            }
            const bool retired_replacement = old_phase == Phase::GpuOwned && slot.job && job->FullySupersedes(*slot.job);
            const bool queued_replacement = !retired_replacement && slot.job &&
                job->FullySupersedesQueued(*slot.job);
            if (!slot.job || !slot.gate.MatchesReplacementTopology(range, inventory, page) ||
                    !(retired_replacement ? slot.gate.BeginReplacement() :
                        queued_replacement && (old_phase == Phase::CpuReadable
                            ? slot.gate.BeginCpuReadableQueuedReplacement() : slot.gate.BeginQueuedReplacement()))) {
                if (slot.gate.State() == Phase::Failed) failed_ = true;
                const auto refused_phase=slot.gate.State();
                slot.busy = false;
                if (failed_) (void)mailbox_.NotifyCoordinator();



                if (!failed_ && queued_read_owner &&
                        (refused_phase==Phase::PublishRequested || refused_phase==Phase::Publishing)) {
                    waited_for_read=true;
                    if (!mailbox_.NotifyCoordinator()) { failed_=true; return {}; }
                    continue;
                }
                return {};
            }
            owned_bytes_ = owned_bytes_ - slot.bytes + bytes;
            slot.job = std::move(job); slot.bytes = bytes;
            slot.sequence = ++sequence_;
            const auto version = ++slot.version;
            const bool committed = slot.gate.CommitReplacement();
            slot.busy = false;


            if (!committed || failed_ || (slot.gate.State() == Phase::PublishRequested &&
                    !mailbox_.NotifyCoordinator())) {
                failed_ = true;
                bool free = false;
                if (slot.busy.compare_exchange_strong(free, true)) {
                    (void)slot.gate.FailUnpublished(); slot.busy = false;
                }
                return {};
            }
            return {&slot.gate, version};
          }
        }
        for (const auto& slot : slots_) {
            const auto phase = slot.gate.State();
            if (phase == Phase::Empty || phase == Phase::Revoked || phase == Phase::Released) continue;
            const auto& old = slot.gate.PhysicalRange();
            if (old.physical_owner == range.physical_owner && Overlaps(old.physical, old.bytes, range.physical, range.bytes))
                return {};
        }
        if (LiveJobs() >= Capacity) return {};
        const auto published=slots_.Published();
        for (std::size_t i=0;i<=published && i<slots_.size();++i) {
            if (i==published) slots_.PublishNext();
            auto& slot=slots_[i];
            const auto phase = slot.gate.State();
            if (phase != Phase::Empty && !(phase == Phase::Released && slot.gate.PhysicalRange() == range)) continue;
            bool idle = false;
            if (!slot.busy.compare_exchange_strong(idle, true)) continue;
            if (slot.job) { slot.busy = false; continue; }
            slot.job = job;
            const auto armed = slot.gate.Arm(range, inventory, page, mailbox_.Backend(),
                cpu_read_residency_ && job->RetainsGpuVersionOnCpuRead());
            const bool committed = armed == Gate::ArmResult::Ready && !failed_ && slot.gate.Commit();
            if (!committed) {
                if (armed == Gate::ArmResult::Ready) (void)slot.gate.CancelUnsubmitted();
                slot.job.reset(); slot.busy = false;
                if (armed == Gate::ArmResult::RestoreFailed) failed_ = true;
                if (failed_) return {};
                continue;
            }
            slot.bytes = bytes; owned_bytes_ += bytes;
            slot.sequence = ++sequence_;
            const auto version = ++slot.version;
            slot.busy = false;


            if (slot.gate.State() == Phase::PublishRequested && !mailbox_.NotifyCoordinator()) {
                failed_ = true;


                bool idle = false;
                if (slot.busy.compare_exchange_strong(idle, true)) {
                    (void)slot.gate.FailUnpublished(); slot.busy = false;
                }
                return {};
            }
            return {&slot.gate, version};
        }
        return {};
    }



    bool IsGpuOwned(const Ticket& ticket) const noexcept {
        for (const auto& slot : slots_) if (&slot.gate == ticket.gate)
            return slot.version == ticket.version && slot.gate.State() == Phase::GpuOwned;
        return false;
    }


    bool IsGpuVersionCurrent(const Ticket& ticket) const noexcept {
        for (const auto& slot : slots_) if (&slot.gate == ticket.gate) {
            const auto phase = slot.gate.State();
            if (slot.version == ticket.version && cpu_read_residency_ && phase == Phase::CpuReadable)
                coherent_hits_.fetch_add(1, std::memory_order_relaxed);
            return slot.version == ticket.version && (phase == Phase::GpuOwned ||
                (cpu_read_residency_ && phase == Phase::CpuReadable));
        }
        return false;
    }


    struct TicketDiagnostic { bool found{}; std::uint64_t version{}; Phase phase{Phase::Empty}; };
    TicketDiagnostic InspectTicket(const Ticket& ticket) const noexcept {
        for (const auto& slot : slots_) if (&slot.gate == ticket.gate)
            return {true, slot.version, slot.gate.State()};
        return {};
    }



    bool AwaitGpuVersionCurrent(const Ticket& ticket) const noexcept {
        if (IsGpuVersionCurrent(ticket)) return true;
        if (!cpu_read_residency_ || failed_ || stopping_) return false;
        for (const auto& slot : slots_) if (&slot.gate == ticket.gate) {
            if (slot.version != ticket.version || !slot.gate.AwaitRetainedReadPublication()) return false;
            return IsGpuVersionCurrent(ticket);
        }
        return false;
    }
    struct ReadResidencyStatistics {
        bool selected{};
        std::uint64_t gpu_version_hits{}, compactions{}, reclaimed_bytes{}, write_releases{};
    };
    ReadResidencyStatistics ReadResidencyStats() const noexcept {
        return {cpu_read_residency_,coherent_hits_.load(std::memory_order_relaxed),
            coherent_compactions_.load(std::memory_order_relaxed),
            coherent_reclaimed_.load(std::memory_order_relaxed),coherent_writes_.load(std::memory_order_relaxed)};
    }
    bool CurrentGpuVersionOverlaps(std::uint64_t address, std::uint64_t bytes) const noexcept {
        if (!cpu_read_residency_) return false;
        for (const auto& slot : slots_) {
            const auto phase = slot.gate.State();
            if (phase == Phase::Empty || phase == Phase::Released || phase == Phase::Revoked) continue;
            for (const auto& alias : slot.gate.Aliases())
                if (Overlaps(address,bytes,alias.address,alias.bytes)) return true;
        }
        return false;
    }
    bool IsCpuReadableContent(const Ticket& ticket, std::uint64_t address,
                              std::uint64_t bytes) const noexcept {
        if (!cpu_read_residency_ || !worker_.joinable() || stopping_ || failed_ ||
            !ticket || !bytes || address > UINT64_MAX - bytes) return false;
        for (const auto& slot : slots_) if (&slot.gate == ticket.gate) {
            if (slot.version != ticket.version || slot.gate.State() != Phase::CpuReadable) return false;
            for (const auto& alias : slot.gate.Aliases())
                if ((alias.protection & Gate::Read) && address >= alias.address &&
                    address - alias.address <= alias.bytes && bytes <= alias.bytes - (address - alias.address))
                    return slot.gate.State() == Phase::CpuReadable;
            return false;
        }
        return false;
    }


    bool GpuOwnedVersionCovers(std::uint64_t address, std::uint64_t bytes) const noexcept {
        if (failed_ || stopping_ || !bytes || address > UINT64_MAX - bytes) return false;
        for (const auto& slot : slots_) {
            const auto phase = slot.gate.State();
            if (phase != Phase::GpuOwned && phase != Phase::PublishRequested && phase != Phase::Publishing) continue;
            for (const auto& alias : slot.gate.Aliases())
                if ((alias.protection & Gate::Read) && address >= alias.address &&
                    address - alias.address <= alias.bytes && bytes <= alias.bytes - (address - alias.address))
                    return true;
        }
        return false;
    }
    Ticket FindCpuReadableContent(std::uint64_t address, std::uint64_t bytes) const noexcept {
        if (!cpu_read_residency_ || !worker_.joinable() || stopping_ || failed_ ||
            !bytes || address > UINT64_MAX - bytes) return {};
        for (const auto& slot : slots_) {
            if (slot.gate.State() != Phase::CpuReadable) continue;
            for (const auto& alias : slot.gate.Aliases())
                if ((alias.protection & Gate::Read) && address >= alias.address &&
                    address - alias.address <= alias.bytes && bytes <= alias.bytes - (address - alias.address) &&
                    slot.gate.State() == Phase::CpuReadable)
                    return {const_cast<Gate*>(&slot.gate), slot.version};
        }
        return {};
    }
    bool ObserveAll() noexcept {
        bool ok = true;
        for (auto& slot : slots_) ok = slot.gate.RequestPublicationAndWait() && ok;
        return ok;
    }
    bool ObserveVirtual(std::uint64_t address, std::uint64_t bytes) noexcept {
        if (!bytes || address > UINT64_MAX - bytes) return false;
        bool ok = true;
        for (auto& slot : slots_) {
            if (slot.gate.State() == Phase::Empty) continue;
            for (const auto& alias : slot.gate.Aliases()) if (Overlaps(address, bytes, alias.address, alias.bytes)) {
                ok = slot.gate.RequestPublicationAndWait() && ok; break;
            }
        }
        return ok;
    }



    bool RevokeReleasedVirtual(std::uint64_t address, std::uint64_t bytes) noexcept {
        if (!bytes || address > UINT64_MAX - bytes) return false;
        bool ok = true;
        for (auto& slot : slots_) {
            if (slot.gate.State() == Phase::Empty) continue;
            for (const auto& alias : slot.gate.Aliases()) if (Overlaps(address, bytes, alias.address, alias.bytes)) {
                bool idle = false;


                while (!slot.busy.compare_exchange_weak(idle, true)) {
                    idle = false; std::this_thread::yield();
                }
                ok = slot.gate.RevokeReleasedTopology() && ok;
                slot.busy = false; break;
            }
        }
        return ok;
    }


    bool HandleCpuFault(std::uint64_t address, bool write) noexcept {
        for (auto& slot : slots_) {
            const auto phase = slot.gate.State();
            if (phase == Phase::Empty || phase == Phase::Released || phase == Phase::Revoked) continue;
            if (slot.gate.HandleCpuFault(address, write)) return true;

            for (const auto& alias : slot.gate.Aliases())
                if (address >= alias.address && address - alias.address < alias.bytes) return false;
        }
        for (auto& slot : slots_) if (slot.gate.State() == Phase::Released && slot.gate.HandleCpuFault(address, write)) return true;
        return false;
    }
    void ReclaimReleased() noexcept {
        for (auto& slot : slots_) {
            const auto phase = slot.gate.State();
            if (phase != Phase::Released && phase != Phase::Revoked && phase != Phase::CpuReadable) continue;
            bool idle = false;
            if (!slot.busy.compare_exchange_strong(idle, true)) continue;


            const auto current = slot.gate.State();
            if (current == Phase::CpuReadable && slot.job) {
                slot.job->TrimCanonicalReadStorage();
                const auto compact = slot.job->OwnedBytes();
                if (!compact || compact > slot.bytes) {
                    failed_ = true; slot.busy = false; (void)mailbox_.NotifyCoordinator(); continue;
                }
                if (compact < slot.bytes) {
                    ++coherent_compactions_; coherent_reclaimed_ += slot.bytes - compact;
                }
                owned_bytes_ -= slot.bytes - compact; slot.bytes = compact;
            } else if (current == Phase::Released || current == Phase::Revoked) {
                slot.job.reset(); owned_bytes_ -= slot.bytes; slot.bytes = 0;
            }
            slot.busy = false;


            if (slot.gate.State() == Phase::CpuWriteRequested && !mailbox_.NotifyCoordinator())
                failed_ = true;
        }
    }


    bool StopAfterGuestQuiescence() noexcept {
        if (!worker_.joinable()) return true;
        if (!ObserveAll()) {


            if (failed_) worker_.join();
            return false;
        }
        stopping_ = true;
        if (!mailbox_.NotifyCoordinator()) return false;
        worker_.join();
        ReclaimReleased();
        for (auto& slot : slots_) if (!slot.gate.ResetAfterGuestQuiescence()) return false;
        slots_.ResetPublishedAfterGuestQuiescence();
        mailbox_.CloseAfterGuestQuiescence();
        return !failed_;
    }


    bool AbandonAfterGuestQuiescence() noexcept {
        if (worker_.joinable()) {
            failed_ = true;
            if (!mailbox_.NotifyCoordinator()) return false;
            worker_.join();
        }
        bool ok = true;
        for (auto& slot : slots_) ok = slot.gate.AbandonRetiredAfterGuestQuiescence() && ok;
        if (!ok) return false;
        for (auto& slot : slots_) { slot.job.reset(); slot.bytes = 0; }
        owned_bytes_ = 0;
        slots_.ResetPublishedAfterGuestQuiescence();
        mailbox_.CloseAfterGuestQuiescence();
        return true;
    }
    std::size_t OwnedBytes() const noexcept { return owned_bytes_ + slots_.ExtraBytes(); }
    bool Failed() const noexcept { return failed_; }
private:
    const Slot* ExactInheritedDependencyCurrent(const BatchRequest& request) const noexcept {
        const auto& input = request.inherited;
        if (!request.inherits_gpu_input || !input.ticket || !input.ticket.version ||
                !input.mapping_owner || !input.mapping_identity ||
                input.mapping_owner != request.mapping_owner ||
                input.mapping_identity != request.mapping_identity || input.range != request.range)
            return nullptr;
        for (const auto& slot : slots_) if (&slot.gate == input.ticket.gate) {
            const auto phase = slot.gate.State();
            if (slot.version != input.ticket.version || slot.gate.PhysicalRange() != input.range ||
                    slot.busy.load() || !slot.job ||
                    (phase != Phase::GpuOwned && !(cpu_read_residency_ && phase == Phase::CpuReadable)))
                return nullptr;
            return &slot;
        }
        return nullptr;
    }
    bool ExactInheritedInputsDisjoint(const Slot& released,
            std::span<const BatchRequest> requests) const noexcept {
        const auto& old = released.gate.PhysicalRange();
        for (const auto& request : requests) if (request.inherits_gpu_input) {
            const auto* input = ExactInheritedDependencyCurrent(request);
            if (!input || input == &released) return false;
            const auto& range = input->gate.PhysicalRange();
            if (old.physical_owner == range.physical_owner &&
                    Overlaps(old.physical,old.bytes,range.physical,range.bytes)) return false;
            for (const auto& a : released.gate.Aliases())
                for (const auto& b : input->gate.Aliases())
                    if (Overlaps(a.address,a.bytes,b.address,b.bytes)) return false;
        }
        return true;
    }
    bool ReleaseCanonicalSlot(Slot& slot) noexcept {
        if (!slot.gate.ReleaseCanonicalReadVersionAndWait()) {
            failed_=true; (void)mailbox_.NotifyCoordinator(); return false;
        }
        bool idle=false;
        while (!slot.busy.compare_exchange_weak(idle,true)) { idle=false;std::this_thread::yield(); }
        const auto phase=slot.gate.State();
        const bool released=phase==Phase::Released || phase==Phase::Revoked;
        if (released) { slot.job.reset();owned_bytes_-=slot.bytes;slot.bytes=0; }
        slot.busy=false;
        if (!released) { failed_=true;(void)mailbox_.NotifyCoordinator(); }
        return released;
    }
    bool RelieveColdReadJobPressure(std::span<const BatchRequest> requests,
            std::size_t added_jobs) noexcept {
        if (slots_.size() == Capacity || !cpu_read_residency_ || added_jobs > Capacity) return false;
        auto live = LiveJobs();
        while (live > Capacity-added_jobs) {
            Slot* oldest{};
            for (auto& slot : slots_) {
                if (!slot.job || slot.gate.State() != Phase::CpuReadable || slot.busy.load()) continue;
                const auto& old = slot.gate.PhysicalRange();
                bool conflict{};
                for (const auto& r : requests) {
                    if ((old.physical_owner == r.range.physical_owner &&
                            Overlaps(old.physical,old.bytes,r.range.physical,r.range.bytes)) ||
                            Overlaps(old.address,old.bytes,r.range.address,r.range.bytes)) conflict=true;
                    for (const auto& alias : slot.gate.Aliases())
                        for (const auto& view : r.inventory) {
                            if (view.physical_owner != r.range.physical_owner ||
                                    !Overlaps(view.physical,view.bytes,r.range.physical,r.range.bytes)) continue;
                            const auto first=std::max(view.physical,r.range.physical);
                            const auto last=std::min(view.physical+view.bytes,r.range.physical+r.range.bytes);
                            if (Overlaps(alias.address,alias.bytes,view.address+first-view.physical,last-first)) conflict=true;
                        }
                }
                if (!conflict && (!oldest || slot.sequence < oldest->sequence)) oldest=&slot;
            }
            if (!oldest) return false;



            if (!oldest->gate.ReleaseCanonicalReadVersionAndWait()) {



                failed_=true;
                (void)mailbox_.NotifyCoordinator();
                return false;
            }
            ++cold_read_releases_;



            bool idle=false;
            while (!oldest->busy.compare_exchange_weak(idle,true)) {
                idle=false;std::this_thread::yield();
            }
            const auto phase=oldest->gate.State();
            if (phase==Phase::Released || phase==Phase::Revoked) {
                oldest->job.reset();owned_bytes_-=oldest->bytes;oldest->bytes=0;
            }
            oldest->busy=false;
            ReclaimReleased();
            const auto next = LiveJobs();
            if (next >= live) return false;
            live = next;
        }
        return true;
    }
    static bool Overlaps(std::uint64_t a, std::uint64_t n, std::uint64_t b, std::uint64_t m) noexcept {
        return n && m && a <= UINT64_MAX - n && b <= UINT64_MAX - m && a < b + m && b < a + n;
    }




    void RelieveBudget() noexcept {
        if (owned_bytes_ <= budget_ / 4u * 3u) return;
        std::size_t resident{};
        for (const auto& slot : slots_) if (slot.gate.State() == Phase::GpuOwned) resident += slot.bytes;
        while (resident > budget_ / 2u) {
            Slot* oldest{};
            for (auto& slot : slots_)
                if (slot.job && slot.gate.State() == Phase::GpuOwned && (!oldest || slot.sequence < oldest->sequence))
                    oldest = &slot;
            if (!oldest) return;
            if (!oldest->gate.RequestPublication()) {
                failed_ = true;
                bool idle = false;
                if (oldest->busy.compare_exchange_strong(idle, true)) {
                    (void)oldest->gate.FailUnpublished(); oldest->busy = false;
                }
                return;
            }
            ++relief_requests_;
            resident = resident > oldest->bytes ? resident - oldest->bytes : 0u;
        }
    }
    void Run() noexcept {
        for (;;) {
            if (!failed_ && !mailbox_.WaitRequest()) failed_ = true;
            if (failed_) {


                for (auto& slot : slots_) {
                    bool idle = false;
                    while (!slot.busy.compare_exchange_weak(idle, true)) { idle = false; std::this_thread::yield(); }
                    (void)slot.gate.FailUnpublished();
                    slot.busy = false;
                }
                return;
            }
            for (auto& slot : slots_) {
                bool idle = false;
                if (!slot.busy.compare_exchange_strong(idle, true)) continue;
                const auto phase = slot.gate.State();
                if (phase == Phase::PublishRequested) {
                    if (!slot.job || !slot.job->Publish(slot.gate)) {
                        (void)slot.gate.FailUnpublished(); failed_ = true;
                    }
                } else if (phase == Phase::CpuWriteRequested) {
                    if (!slot.gate.ReleaseCpuReadable()) failed_ = true;
                    else coherent_writes_.fetch_add(1, std::memory_order_relaxed);
                } else if (phase == Phase::CancelRequested) {
                    if (!slot.gate.CancelUnsubmitted()) failed_ = true;
                }
                slot.busy = false;
            }
            if (stopping_) return;

        }
    }
    TopologyStorage slots_;
    Mailbox mailbox_;
    std::thread worker_;
    std::atomic<bool> stopping_{}, failed_{};
    std::size_t budget_{}, owned_bytes_{};
    std::uint64_t sequence_{}, relief_requests_{}, image_pressure_publications_{};
    std::uint64_t cold_read_releases_{};
    std::uint64_t canonical_topology_releases_{};
    std::uint64_t exact_inherited_canonical_handoffs_{};
    bool relief_{};
    bool cpu_read_residency_{};
    bool exact_inherited_canonical_handoff_{};
    BatchRefusal last_batch_refusal_{};
    mutable std::atomic<std::uint64_t> coherent_hits_{};
    std::atomic<std::uint64_t> coherent_writes_{};
    std::atomic<std::uint64_t> coherent_compactions_{}, coherent_reclaimed_{};
};
}
#endif
