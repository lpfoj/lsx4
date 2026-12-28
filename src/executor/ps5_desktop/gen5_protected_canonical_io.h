// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH) && defined(__linux__)
#include "gen5_gpu_output_authority.h"
#include "gen5_canonical_image_update.h"
#include <algorithm>
#include <cerrno>
#include <climits>
#include <cstring>
#include <fcntl.h>
#include <memory>
#include <span>
#include <sys/mman.h>
#include <unistd.h>

namespace Lsx4::Ps5Desktop {










class Gen5ProtectedCanonicalIo {
public:
    class Receipt {
    public:
        const Gen5GpuOutputAuthority::Range& Range() const noexcept { return range_; }
        bool Read(std::span<std::uint8_t> bytes) const noexcept {
            return bytes.size() == range_.bytes && owner_->Transfer(range_.address, bytes.data(), bytes.size(), false);
        }
        bool ReadPreserved(const Gen5CanonicalImageUpdate& plan,std::span<std::uint8_t> bytes) const noexcept {
            if (bytes.size()!=range_.bytes || plan.Geometry().guest_bytes!=range_.bytes) return false;
            if (!plan.HasPreservedMap()) return Read(bytes);
            for (const auto& run:plan.PreservedRanges()) {
                if (!run.bytes || run.offset>bytes.size() || run.bytes>bytes.size()-run.offset ||
                        !owner_->Transfer(range_.address+run.offset,bytes.data()+run.offset,run.bytes,false)) return false;
            }
            return true;
        }
        bool Write(std::span<const std::uint8_t> bytes) const noexcept {
            return bytes.size() == range_.bytes && owner_->Transfer(range_.address,
                const_cast<std::uint8_t*>(bytes.data()), bytes.size(), true);
        }
    private:
        friend class Gen5ProtectedCanonicalIo;
        Receipt() = default;

        std::shared_ptr<Gen5ProtectedCanonicalIo> owner_;
        std::shared_ptr<const void> mapping_lease_;
        Gen5GpuOutputAuthority::Range range_;
    };
    static std::shared_ptr<Gen5ProtectedCanonicalIo> OpenForCurrentProcess() noexcept {
        try {
            auto result = std::shared_ptr<Gen5ProtectedCanonicalIo>(new Gen5ProtectedCanonicalIo);
            result->fd_ = open("/proc/self/mem", O_RDWR | O_CLOEXEC);
            if (result->fd_ < 0 || !result->ProbeOwnPrivatePage()) return {};
            return result;
        } catch (const std::bad_alloc&) { return {}; }
    }
    ~Gen5ProtectedCanonicalIo() { if (fd_ >= 0) (void)close(fd_); }
    Gen5ProtectedCanonicalIo(const Gen5ProtectedCanonicalIo&) = delete;





    static std::shared_ptr<const Receipt> AdmitPrivate(
            const std::shared_ptr<Gen5ProtectedCanonicalIo>& access,
            Gen5GpuOutputAuthority::Range range, std::shared_ptr<const void> mapping_lease) noexcept {
        if (!access || access->fd_ < 0 || !mapping_lease || !range.address || !range.bytes ||
                !range.physical_owner || range.bytes > SIZE_MAX || range.address > INT64_MAX ||
                range.bytes > std::uint64_t{INT64_MAX} - range.address ||
                range.physical > UINT64_MAX - range.bytes) return {};
        try {
            auto result = std::shared_ptr<Receipt>(new Receipt);
            result->owner_ = access; result->mapping_lease_ = std::move(mapping_lease);
            result->range_ = range;
            return result;
        } catch (const std::bad_alloc&) { return {}; }
    }
private:
    Gen5ProtectedCanonicalIo() = default;
    bool Transfer(std::uint64_t address, void* bytes, std::size_t count, bool write) const noexcept {
        if (fd_ < 0 || !bytes || !count || address > INT64_MAX || count > std::uint64_t{INT64_MAX} - address)
            return false;
        std::size_t completed{};
        while (completed < count) {
            const auto chunk = std::min(count - completed, static_cast<std::size_t>(SSIZE_MAX));
            auto* cursor = static_cast<std::uint8_t*>(bytes) + completed;
            const auto at = static_cast<off_t>(address + completed);
            const auto done = write ? pwrite(fd_, cursor, chunk, at) : pread(fd_, cursor, chunk, at);
            if (done < 0 && errno == EINTR) continue;
            if (done <= 0 || static_cast<std::size_t>(done) > chunk) return false;
            completed += static_cast<std::size_t>(done);
        }
        return true;
    }
    bool ProbeOwnPrivatePage() const noexcept {
        const auto page_size = sysconf(_SC_PAGESIZE);
        if (page_size != 4096 && page_size != 16384) return false;
        void* page = mmap(nullptr, static_cast<std::size_t>(page_size), PROT_READ | PROT_WRITE,
            MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        if (page == MAP_FAILED) return false;
        auto* p = static_cast<std::uint8_t*>(page);
        p[0] = 0x37; p[page_size - 1] = 0x91;
        bool valid = mprotect(page, static_cast<std::size_t>(page_size), PROT_NONE) == 0;
        const auto base = reinterpret_cast<std::uint64_t>(page);
        std::uint8_t first{}, last{}, changed = 0xc5;
        valid = valid && Transfer(base, &first, 1, false) && first == 0x37 &&
            Transfer(base + page_size - 1, &last, 1, false) && last == 0x91 &&
            Transfer(base + page_size - 1, &changed, 1, true) &&
            Transfer(base + page_size - 1, &last, 1, false) && last == changed;

        const bool restored = mprotect(page, static_cast<std::size_t>(page_size), PROT_READ | PROT_WRITE) == 0;
        valid = valid && restored && p[0] == 0x37 && p[page_size - 1] == changed;
        const bool removed = munmap(page, static_cast<std::size_t>(page_size)) == 0;
        return valid && removed;
    }
    int fd_{-1};
};
}
#endif
