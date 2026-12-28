// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <memory>
#include <span>
#include <utility>

namespace Lsx4::Ps5Desktop {




class Gen5SnapshotScratch {
public:
    explicit Gen5SnapshotScratch(std::size_t budget = 64u * 1024u * 1024u)
        : budget_(budget) {}
    class Lease {
    public:
        Lease(const Lease&) = delete;
        Lease& operator=(const Lease&) = delete;
        ~Lease() {
            if (capacity_ <= owner_.budget_ && capacity_ > owner_.capacity_) {
                owner_.buffer_ = std::move(buffer_);
                owner_.capacity_ = capacity_;
            }
        }
        template<class Read> bool ReadAll(Read&& read) {
            valid_ = false;
            if (size_ && !read(buffer_.get(), size_)) return false;
            valid_ = true;
            return true;
        }


        template<class Generate> bool GenerateAll(Generate&& generate) {
            valid_ = false;
            if (size_ && !generate(buffer_.get(), size_)) return false;
            valid_ = true;
            return true;
        }
        void Zero() {
            if (size_) std::memset(buffer_.get(), 0, size_);
            valid_ = true;
        }
        std::span<const std::uint8_t> Bytes() const {
            return valid_ ? std::span<const std::uint8_t>{buffer_.get(), size_}
                          : std::span<const std::uint8_t>{};
        }
#if defined(LSX4_PS5_DESKTOP_PATH)





        std::unique_ptr<std::uint8_t[]> ReleaseExactValid() noexcept {
            if (!size_ || !valid_ || !buffer_ || capacity_ != size_) return {};
            size_ = 0;
            capacity_ = 0;
            valid_ = false;
            return std::move(buffer_);
        }
#endif
    private:
        friend class Gen5SnapshotScratch;
        Lease(Gen5SnapshotScratch& owner, std::size_t size) : owner_(owner), size_(size) {
            if (size <= owner.capacity_) {
                capacity_ = std::exchange(owner.capacity_, 0);
                buffer_ = std::move(owner.buffer_);
            } else {


                owner.buffer_.reset();
                owner.capacity_ = 0;
                buffer_.reset(new std::uint8_t[size]);
                capacity_ = size;
            }
        }
        Gen5SnapshotScratch& owner_;
        std::unique_ptr<std::uint8_t[]> buffer_;
        std::size_t size_{}, capacity_{};
        bool valid_{};
    };
    Lease Acquire(std::size_t size) { return Lease{*this, size}; }
#if defined(LSX4_PS5_DESKTOP_PATH)




    Lease AcquireExact(std::size_t size) {
        if (capacity_ != size) {
            buffer_.reset();
            capacity_ = 0;
        }
        return Lease{*this, size};
    }
#endif
    std::size_t RetainedBytes() const { return capacity_; }
private:
    std::size_t budget_{}, capacity_{};
    std::unique_ptr<std::uint8_t[]> buffer_;
};
}
