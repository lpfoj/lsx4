// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <array>
#include <cstdint>
#include <initializer_list>
#include <iterator>
#include <map>
#include <memory>
#include <stdexcept>
#include <type_traits>
#include <utility>

namespace Lsx4::Ps5Desktop {




class Gen5RegisterBank {
public:
    using value_type = std::pair<std::uint32_t, std::uint32_t>;
    static constexpr std::size_t DenseWords = 1024u;
private:
    using Overflow = std::map<std::uint32_t, value_type>;
    std::array<value_type, DenseWords> values_{};
    std::array<std::uint64_t, DenseWords / 64u> present_{};
    std::size_t dense_size_{};


    std::unique_ptr<Overflow> overflow_;
    bool Present(std::size_t i) const noexcept {
        return (present_[i / 64u] & (UINT64_C(1) << (i % 64u))) != 0u;
    }
    template<bool Const> class Cursor {
        friend class Gen5RegisterBank;
        using Bank = std::conditional_t<Const, const Gen5RegisterBank, Gen5RegisterBank>;
        using Tail = std::conditional_t<Const, Overflow::const_iterator, Overflow::iterator>;
        Bank* bank_{};
        std::size_t at_{DenseWords};
        Tail tail_{};
        Cursor(Bank* bank, std::size_t at, Tail tail) : bank_(bank), at_(at), tail_(tail) {}
        void Skip() { while (at_ < DenseWords && !bank_->Present(at_)) ++at_; }
    public:
        using value_type = Gen5RegisterBank::value_type;
        using difference_type = std::ptrdiff_t;
        using iterator_category = std::forward_iterator_tag;
        using reference = std::conditional_t<Const, const value_type&, value_type&>;
        using pointer = std::conditional_t<Const, const value_type*, value_type*>;
        Cursor() = default;
        reference operator*() const { return at_ < DenseWords ? bank_->values_[at_] : tail_->second; }
        pointer operator->() const { return &**this; }
        Cursor& operator++() {
            if (at_ < DenseWords) { ++at_; Skip(); }
            else ++tail_;
            return *this;
        }
        Cursor operator++(int) { auto previous = *this; ++*this; return previous; }
        bool operator==(const Cursor& other) const {
            return bank_ == other.bank_ && at_ == other.at_ &&
                (!bank_ || at_ < DenseWords || !bank_->overflow_ || tail_ == other.tail_);
        }
    };
public:
    using iterator = Cursor<false>;
    using const_iterator = Cursor<true>;
    Gen5RegisterBank() = default;
    Gen5RegisterBank(const Gen5RegisterBank& other)
        : values_(other.values_), present_(other.present_), dense_size_(other.dense_size_),
          overflow_(other.overflow_ && !other.overflow_->empty()
              ? std::make_unique<Overflow>(*other.overflow_) : nullptr) {}
    Gen5RegisterBank(Gen5RegisterBank&&) noexcept = default;
    Gen5RegisterBank& operator=(Gen5RegisterBank&&) noexcept = default;
    Gen5RegisterBank& operator=(const Gen5RegisterBank& other) {
        if (this != &other) { Gen5RegisterBank copy(other); *this = std::move(copy); }
        return *this;
    }
    Gen5RegisterBank(std::initializer_list<value_type> entries) {
        for (const auto& [key, value] : entries) emplace(key, value);
    }
    std::size_t size() const noexcept { return dense_size_ + (overflow_ ? overflow_->size() : 0u); }
    bool empty() const noexcept { return size() == 0u; }
    bool contains(std::uint32_t key) const {
        return key < DenseWords ? Present(key) : overflow_ && overflow_->contains(key);
    }
    iterator end() { return {this, DenseWords, overflow_ ? overflow_->end() : Overflow::iterator{}}; }
    const_iterator end() const { return {this, DenseWords, overflow_ ? overflow_->cend() : Overflow::const_iterator{}}; }
    iterator begin() { iterator it{this, 0u, overflow_ ? overflow_->begin() : Overflow::iterator{}}; it.Skip(); return it; }
    const_iterator begin() const { const_iterator it{this, 0u, overflow_ ? overflow_->cbegin() : Overflow::const_iterator{}}; it.Skip(); return it; }
    iterator find(std::uint32_t key) {
        if (key < DenseWords) return Present(key) ? iterator{this, key, overflow_ ? overflow_->begin() : Overflow::iterator{}} : end();
        return overflow_ ? iterator{this, DenseWords, overflow_->find(key)} : end();
    }
    const_iterator find(std::uint32_t key) const {
        if (key < DenseWords) return Present(key) ? const_iterator{this, key, overflow_ ? overflow_->cbegin() : Overflow::const_iterator{}} : end();
        return overflow_ ? const_iterator{this, DenseWords, overflow_->find(key)} : end();
    }
    std::pair<iterator, bool> emplace(std::uint32_t key, std::uint32_t value) {
        if (key >= DenseWords) {
            if (!overflow_) overflow_ = std::make_unique<Overflow>();
            auto [at, inserted] = overflow_->try_emplace(key, value_type{key, value});
            return {iterator{this, DenseWords, at}, inserted};
        }
        const bool inserted = !Present(key);
        if (inserted) {
            present_[key / 64u] |= UINT64_C(1) << (key % 64u);
            values_[key] = {key, value}; ++dense_size_;
        }
        return {iterator{this, key, overflow_ ? overflow_->begin() : Overflow::iterator{}}, inserted};
    }
    std::pair<iterator, bool> try_emplace(std::uint32_t key, std::uint32_t value = 0u) {
        return emplace(key, value);
    }
    std::uint32_t& operator[](std::uint32_t key) { return emplace(key, 0u).first->second; }
    std::uint32_t& at(std::uint32_t key) {
        auto it = find(key); if (it == end()) throw std::out_of_range("AGC register absent");
        return it->second;
    }
    const std::uint32_t& at(std::uint32_t key) const {
        auto it = find(key); if (it == end()) throw std::out_of_range("AGC register absent");
        return it->second;
    }
    std::size_t erase(std::uint32_t key) {
        if (key >= DenseWords) return overflow_ ? overflow_->erase(key) : 0u;
        if (!Present(key)) return 0u;
        present_[key / 64u] &= ~(UINT64_C(1) << (key % 64u)); --dense_size_; return 1u;
    }
    void clear() noexcept { present_.fill(0u); dense_size_ = 0u; overflow_.reset(); }
    bool operator==(const Gen5RegisterBank& other) const {
        if (present_ != other.present_ || size() != other.size() ||
                (overflow_ && !overflow_->empty() && (!other.overflow_ || *overflow_ != *other.overflow_))) return false;
        for (std::size_t i = 0; i < DenseWords; ++i)
            if (Present(i) && values_[i].second != other.values_[i].second) return false;
        return true;
    }
};
}
#endif
