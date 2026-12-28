// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once





#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <limits>
#include <span>
#include <string_view>

namespace Lsx4::Ps5Desktop::AvPlayer {
struct MemoryCallbacks {
    std::uint64_t object{}, allocate{}, deallocate{}, allocate_texture{}, deallocate_texture{};
};
struct FileCallbacks {
    std::uint64_t object{}, open{}, close{}, read_offset{}, size{};
};
struct EventCallbacks { std::uint64_t object{}, callback{}; };
struct InitData {
    MemoryCallbacks memory;
    FileCallbacks file;
    EventCallbacks event;
    std::uint32_t debug_level{}, base_priority{};
    std::int32_t framebuffers{};
    std::uint8_t auto_start{}, reserved[3]{};
    std::uint64_t language{};
};
static_assert(sizeof(MemoryCallbacks) == 40 && sizeof(FileCallbacks) == 40);
static_assert(sizeof(InitData) == 120 && offsetof(InitData, language) == 112);
static_assert(offsetof(InitData, event) == 80 && offsetof(InitData, framebuffers) == 104);



struct GuestAccess {
    std::function<bool(std::uint64_t, void*, std::size_t)> read;
    std::function<bool(std::uint64_t, const void*, std::size_t)> write;
    std::function<bool(std::uint64_t, std::size_t)> writable;
    std::function<bool(std::uint64_t, std::span<const std::uint64_t>, std::uint64_t&)> call;

    bool Call(std::uint64_t address, std::initializer_list<std::uint64_t> args,
              std::uint64_t& result) const noexcept {
        result = 0;
        try { return address && call && call(address, {args.begin(), args.size()}, result); }
        catch (...) { return false; }
    }
};

class GuestBuffer {
public:
    GuestBuffer(const GuestAccess& access, MemoryCallbacks callbacks)
        : access_(access), callbacks_(callbacks) {}
    ~GuestBuffer() { Reset(); }
    GuestBuffer(const GuestBuffer&) = delete;
    GuestBuffer& operator=(const GuestBuffer&) = delete;

    bool Allocate(std::uint32_t bytes, bool texture = false, std::uint32_t alignment = 256) {
        if (address_ || !bytes || !alignment || (alignment & (alignment - 1))) return false;
        const auto alloc = texture ? callbacks_.allocate_texture : callbacks_.allocate;
        const auto release = texture ? callbacks_.deallocate_texture : callbacks_.deallocate;
        std::uint64_t address{};
        if (!release || !access_.Call(alloc, {callbacks_.object, alignment, bytes}, address) ||
            !address) return false;

        if ((address & (alignment - 1)) || !access_.writable ||
            !access_.writable(address, bytes)) return false;
        address_ = address; bytes_ = bytes; release_ = release;
        return true;
    }
    void Reset() noexcept {
        const auto old = address_;
        address_ = 0; bytes_ = 0;
        if (old) { std::uint64_t ignored{}; access_.Call(release_, {callbacks_.object, old}, ignored); }
    }
    bool Read(void* destination, std::size_t bytes, std::size_t offset = 0) const {
        return Fits(bytes, offset) && access_.read && access_.read(address_ + offset, destination, bytes);
    }
    bool Write(const void* source, std::size_t bytes, std::size_t offset = 0) const {
        return Fits(bytes, offset) && access_.write && access_.write(address_ + offset, source, bytes);
    }
    bool Writable(std::size_t bytes) const {
        return Fits(bytes, 0) && access_.writable && access_.writable(address_, bytes);
    }
    std::uint64_t Address() const { return address_; }
    std::uint32_t Size() const { return bytes_; }
private:
    bool Fits(std::size_t bytes, std::size_t offset) const {
        return address_ && offset <= bytes_ && bytes <= bytes_ - offset &&
               offset <= UINT64_MAX - address_ && bytes <= UINT64_MAX - (address_ + offset);
    }
    const GuestAccess& access_;
    MemoryCallbacks callbacks_;
    std::uint64_t address_{}, release_{};
    std::uint32_t bytes_{};
};

class GuestFile {
public:
    static constexpr std::uint32_t ChunkBytes = 64 * 1024;
    static constexpr std::int32_t ReadError = -1;


    GuestFile(const GuestAccess& access, MemoryCallbacks memory, FileCallbacks file)
        : access_(access), file_(file), scratch_(access, memory), path_(access, memory) {}
    ~GuestFile() { Close(); }
    GuestFile(const GuestFile&) = delete;
    GuestFile& operator=(const GuestFile&) = delete;
    bool Open(std::string_view path) {
        if (busy_ || opened_ || path.empty() || path.size() > 4095 ||
            path.find('\0') != std::string_view::npos ||
            !file_.open || !file_.close || !file_.read_offset || !file_.size) return false;
        Busy busy{busy_};
        if (!path_.Allocate(static_cast<std::uint32_t>(path.size() + 1))) return false;
        const char terminator = 0;
        if (!path_.Write(path.data(), path.size()) || !path_.Write(&terminator, 1, path.size())) {
            path_.Reset(); return false;
        }
        std::uint64_t result{};
        if (!access_.Call(file_.open, {file_.object, path_.Address()}, result) ||
            static_cast<std::int32_t>(result) < 0) { path_.Reset(); return false; }
        opened_ = true;

        if (!access_.Call(file_.size, {file_.object}, size_) || !size_ || size_ > INT64_MAX ||
            !scratch_.Allocate(ChunkBytes)) { CloseOwned(); return false; }
        position_ = 0;
        return true;
    }
    std::int32_t Read(std::span<std::uint8_t> output) noexcept {
        if (busy_ || !opened_) return ReadError;
        Busy busy{busy_};
        if (output.empty() || position_ >= size_) return 0;
        const auto wanted = static_cast<std::uint32_t>(std::min<std::uint64_t>(
            std::min<std::size_t>(output.size(), ChunkBytes), size_ - position_));
        try {
            if (!scratch_.Writable(wanted)) return ReadError;
            std::uint64_t value{};
            if (!access_.Call(file_.read_offset,
                {file_.object, scratch_.Address(), position_, wanted}, value)) return ReadError;
            const auto received = static_cast<std::int32_t>(value);
            if (received < 0 || static_cast<std::uint32_t>(received) > wanted) return ReadError;
            if (received && !scratch_.Read(output.data(), received)) return ReadError;
            position_ += static_cast<std::uint32_t>(received);
            return received;
        } catch (...) { return ReadError; }
    }


    std::int64_t Seek(std::int64_t offset, int whence) {
        if (busy_ || !opened_ || whence < 0 || whence > 2) return -1;
        const auto base = whence == 0 ? 0 : (whence == 1 ? position_ : size_);
        std::uint64_t next{};
        if (offset >= 0) {
            if (static_cast<std::uint64_t>(offset) > size_ - base) return -1;
            next = base + static_cast<std::uint64_t>(offset);
        } else {
            const auto magnitude = static_cast<std::uint64_t>(-(offset + 1)) + 1;
            if (magnitude > base) return -1;
            next = base - magnitude;
        }
        position_ = next;
        return static_cast<std::int64_t>(next);
    }
    bool Close() noexcept {
        if (busy_) return false;
        Busy busy{busy_};
        return CloseOwned();
    }
    std::uint64_t Size() const { return size_; }
    std::uint64_t Position() const { return position_; }
private:
    struct Busy { bool& state; explicit Busy(bool& b) : state(b) { state = true; } ~Busy() { state = false; } };
    bool CloseOwned() noexcept {
        const bool was_open = opened_;
        opened_ = false; size_ = 0; position_ = 0;
        bool ok = true;
        if (was_open) {
            std::uint64_t result{};
            ok = access_.Call(file_.close, {file_.object}, result) && static_cast<std::int32_t>(result) >= 0;
        }
        scratch_.Reset(); path_.Reset();
        return ok;
    }
    const GuestAccess& access_;
    FileCallbacks file_;
    GuestBuffer scratch_, path_;
    std::uint64_t size_{}, position_{};
    bool opened_{}, busy_{};
};
}
