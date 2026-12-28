// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <mutex>
#include <thread>
#include <vector>

#include <unistd.h>
#include "executor/ps5_desktop/scoped_transform_worker_role.h"
#ifdef __ANDROID__
#include <pthread.h>
#include <sched.h>
#include "common/thread.h"
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <android/log.h>
#include <cerrno>
#endif
#endif

namespace Lsx4::Ps5Desktop {

#ifdef __ANDROID__
struct AndroidTransformWorkerRole {
    using Placement=cpu_set_t;
    bool Capture(Placement& mask)const {
#if defined(LSX4_PS5_DESKTOP_PATH)
        const auto result=sched_getaffinity(0,sizeof(mask),&mask);
        if(result!=0) {
            static std::atomic<unsigned> failures{};
            if(failures.fetch_add(1,std::memory_order_relaxed)<3u)
                __android_log_print(ANDROID_LOG_WARN,"LSX4-PS5-GFX",
                    "transform-role capture result=%d errno=%d",result,errno);
        }
        return result==0;
#else
        return sched_getaffinity(0,sizeof(mask),&mask)==0;
#endif
    }
    void EnterCompute()const {
#if defined(LSX4_PS5_DESKTOP_PATH)
        const auto result=Common::ApplyCurrentThreadAffinity(Common::ThreadAffinityClass::GuestCompute);
        static std::atomic<unsigned> reports{};
        if(reports.fetch_add(1,std::memory_order_relaxed)<3u) {
            Placement actual{};
            const auto read=sched_getaffinity(0,sizeof(actual),&actual);
            std::uint64_t mask{};
            if(read==0) for(unsigned cpu=0;cpu<64u;++cpu)
                if(CPU_ISSET(cpu,&actual)) mask|=UINT64_C(1)<<cpu;
            __android_log_print(ANDROID_LOG_INFO,"LSX4-PS5-GFX",
                "transform-role entered=%u read=%d actual-mask=%llx",unsigned(result),read,
                (unsigned long long)mask);
        }
#else
        (void)Common::ApplyCurrentThreadAffinity(Common::ThreadAffinityClass::GuestCompute);
#endif
    }
    void Restore(const Placement& mask)const{(void)sched_setaffinity(0,sizeof(mask),&mask);}
};
#endif





class Ps5ParallelWork {
public:
#if defined(LSX4_PS5_DESKTOP_PATH)


    static void SelectTitleParallelPolicy(bool selected) noexcept {
        TitleParallelPolicyFlag().store(selected,std::memory_order_release);
    }
#endif
    static Ps5ParallelWork& Instance() {
        static auto* pool = new Ps5ParallelWork(3u);
        return *pool;
    }



    static bool Enabled() {
        static std::atomic<std::int64_t> checked_at{-1};
        static std::atomic<bool> enabled{true};
        const auto now = std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::steady_clock::now().time_since_epoch()).count();
        const auto last = checked_at.load(std::memory_order_relaxed);
        if (last < 0 || now - last >= 2000) {
            checked_at.store(now, std::memory_order_relaxed);
            enabled.store(::access("/data/user/0/app.lsx4.android/files/lsx4-home/"
                                   "claude-ps5-serial-transform", F_OK) != 0,
                          std::memory_order_relaxed);
        }
        return enabled.load(std::memory_order_relaxed);
    }




    static bool ReservedSharesEnabled() {
#if defined(LSX4_PS5_DESKTOP_PATH)
        if (TitleParallelPolicyFlag().load(std::memory_order_acquire)) return true;
#endif
        static std::atomic<std::int64_t> checked_at{-1};
        static std::atomic<bool> enabled{false};
        const auto now = std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::steady_clock::now().time_since_epoch()).count();
        const auto last = checked_at.load(std::memory_order_relaxed);
        if (last < 0 || now - last >= 2000) {
            checked_at.store(now, std::memory_order_relaxed);
            enabled.store(::access("/data/user/0/app.lsx4.android/files/lsx4-home/"
                                   "diag-ps5-transform-reserved-shares", F_OK) == 0,
                          std::memory_order_relaxed);
        }
        return enabled.load(std::memory_order_relaxed);
    }



    void For(std::uint32_t count, std::uint32_t parts, std::uint32_t granule,
             const std::function<void(std::uint32_t, std::uint32_t)>& body) {
        if (granule == 0u) granule = 1u;
        const std::uint32_t granules = (count + granule - 1u) / granule;
        parts = std::min<std::uint32_t>(
            parts, std::min<std::uint32_t>(granules, static_cast<std::uint32_t>(workers_) + 1u));
        std::unique_lock submit{submit_mutex_, std::try_to_lock};
        if (parts <= 1u || workers_ == 0u || !submit.owns_lock() || !Enabled()) {
            body(0u, count);
            return;
        }
        std::uint64_t generation{};
        {
            std::lock_guard lock{mutex_};
            body_ = &body;
            count_ = count;
            granule_ = granule;
            granules_ = granules;
            parts_ = parts;
            remaining_ = parts;
            reserved_shares_ = ReservedSharesEnabled();
            generation = ++generation_ & 0xffffffffu;
            claim_.store((generation << 32) | (std::uint64_t{parts} << 24),
                         std::memory_order_release);
        }
        wake_.notify_all();
        if (reserved_shares_) RunPart(0u);
        else RunShares(generation);
        std::unique_lock lock{mutex_};
        done_.wait(lock, [&] { return remaining_ == 0u; });
        body_ = nullptr;
    }

private:
#if defined(LSX4_PS5_DESKTOP_PATH)
    static std::atomic<bool>& TitleParallelPolicyFlag() noexcept {
        static std::atomic<bool> selected{false};
        return selected;
    }
#endif
#ifdef __ANDROID__
    static bool WorkerRoleEnabled() {
#if defined(LSX4_PS5_DESKTOP_PATH)
        if (TitleParallelPolicyFlag().load(std::memory_order_acquire)) return true;
#endif
        static std::atomic<std::int64_t> checked_at{-1};
        static std::atomic<bool> enabled{false};
        const auto now=std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::steady_clock::now().time_since_epoch()).count();
        const auto last=checked_at.load(std::memory_order_relaxed);
        if(last<0 || now-last>=2000) {
            checked_at.store(now,std::memory_order_relaxed);
            enabled.store(::access("/data/user/0/app.lsx4.android/files/lsx4-home/"
                                   "diag-ps5-transform-worker-role",F_OK)==0,
                          std::memory_order_relaxed);
        }
        return enabled.load(std::memory_order_relaxed);
    }
#endif
    explicit Ps5ParallelWork(std::uint32_t workers) {
        for (std::uint32_t i = 0; i < workers; ++i) {
            try {
                std::thread([this, i] { Worker(i + 1u); }).detach();
                ++workers_;
            } catch (...) {
                break;
            }
        }
    }




    void RunPart(std::uint32_t part) {
        const std::uint32_t first = static_cast<std::uint32_t>(
            std::uint64_t(granules_) * part / parts_);
        const std::uint32_t last = static_cast<std::uint32_t>(
            std::uint64_t(granules_) * (part + 1u) / parts_);
        const std::uint32_t begin = first * granule_;
        const std::uint32_t end = std::min(count_, last * granule_);
        if (begin < end) (*body_)(begin, end);
        std::lock_guard lock{mutex_};
        if (--remaining_ == 0u) done_.notify_all();
    }

    void RunShares(std::uint64_t generation) {
        for (;;) {
            auto current = claim_.load(std::memory_order_acquire);
            std::uint32_t part{};
            for (;;) {
                if ((current >> 32) != generation) return;
                part = static_cast<std::uint32_t>(current & 0xffffffu);
                const auto parts = static_cast<std::uint32_t>((current >> 24) & 0xffu);
                if (part >= parts) return;
                if (claim_.compare_exchange_weak(current, current + 1u,
                                                 std::memory_order_acq_rel,
                                                 std::memory_order_acquire)) break;
            }
            RunPart(part);
        }
    }

    void Worker(std::uint32_t reserved_part) {
#ifdef __ANDROID__
        (void)pthread_setname_np(pthread_self(),"ps5-xform");
#endif
        std::uint64_t seen{};
        for (;;) {
            std::uint64_t generation{};
            bool reserved{};
            {
                std::unique_lock lock{mutex_};
                wake_.wait(lock, [&] { return generation_ != seen && body_ != nullptr; });
                seen = generation_;
                generation = generation_ & 0xffffffffu;
                reserved = reserved_shares_;


                if (reserved && reserved_part >= parts_) continue;
            }
#ifdef __ANDROID__
            AndroidTransformWorkerRole backend;
            const ScopedTransformWorkerRole placement{WorkerRoleEnabled(),backend};
#endif
            if (reserved) RunPart(reserved_part);
            else RunShares(generation);
        }
    }

    std::uint32_t workers_{};
    std::mutex submit_mutex_;
    std::mutex mutex_;
    std::condition_variable wake_, done_;
    const std::function<void(std::uint32_t, std::uint32_t)>* body_{};
    std::uint32_t count_{}, granule_{1u}, granules_{}, parts_{}, remaining_{};
    bool reserved_shares_{};
    std::atomic<std::uint64_t> claim_{};
    std::uint64_t generation_{};
};

}
