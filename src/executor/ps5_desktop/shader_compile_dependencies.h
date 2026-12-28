// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <algorithm>
#include <cstdint>
#include <span>
#include <vector>
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <array>
#include <memory>
#endif

namespace Lsx4::Ps5Desktop {



class ShaderCompileDependencies {
    struct Word { std::uint64_t address; std::uint32_t value; };
    std::vector<Word> words;
    std::vector<std::uint32_t> code;
#if defined(LSX4_PS5_DESKTOP_PATH)
    std::shared_ptr<const std::vector<std::uint32_t>> shared_code;
    std::span<const std::uint32_t> Code() const {
        return shared_code ? std::span<const std::uint32_t>{*shared_code} : code;
    }
#endif
    bool complete{true};
public:
    static constexpr std::size_t MaxWords = 16384;
    using Reader = bool (*)(void*, std::uint64_t, std::uint32_t*);
    struct Capture {
        ShaderCompileDependencies& dependencies;
        Reader reader;
        void* context;
        static bool Read(void* opaque, std::uint64_t address, std::uint32_t* output) {
            if (!opaque || !output) return false;
            auto& capture = *static_cast<Capture*>(opaque);
            std::uint32_t value{};
            if (!capture.reader || !capture.reader(capture.context, address, &value)) {
                capture.dependencies.complete = false;
                return false;
            }
            auto& entries = capture.dependencies.words;
            const auto found = std::find_if(entries.begin(), entries.end(),
                [&](const Word& word) { return word.address == address; });
            if (found != entries.end()) {
                if (found->value != value) capture.dependencies.complete = false;
            } else if (entries.size() < MaxWords) {
                entries.push_back({address, value});
            } else {
                capture.dependencies.complete = false;
            }
            *output = value;
            return true;
        }
    };
    void SetCode(std::span<const std::uint32_t> source) {
#if defined(LSX4_PS5_DESKTOP_PATH)
        shared_code.reset();
#endif
        code.assign(source.begin(), source.end());
    }
#if defined(LSX4_PS5_DESKTOP_PATH)
    void SetCodeShared(std::span<const std::uint32_t> source,
            std::shared_ptr<const std::vector<std::uint32_t>> owner) {


        if (!owner || owner->size() != source.size() ||
                !std::equal(owner->begin(),owner->end(),source.begin())) {
            SetCode(source); return;
        }
        code.clear();
        shared_code = std::move(owner);
    }
#endif
    bool Matches(std::span<const std::uint32_t> source, Reader read, void* context) const {
#if defined(LSX4_PS5_DESKTOP_PATH)
        const auto code = Code();
#endif
        if (!complete || !read || code.empty() || code.size() != source.size() ||
            !std::equal(code.begin(), code.end(), source.begin())) return false;
        for (const auto& word : words) {
            std::uint32_t current{};
            if (!read(context, word.address, &current) || current != word.value) return false;
        }
        return true;
    }
#if defined(LSX4_PS5_DESKTOP_PATH)
    static constexpr std::size_t MaxBatchWords = 64;
    using BatchReader = bool (*)(void*, const std::uint64_t*, std::uint32_t*, std::size_t);
    bool MatchesBatched(std::span<const std::uint32_t> source, Reader fallback,
                        BatchReader read, void* context) const {
        if (!read) return Matches(source, fallback, context);
        const auto code = Code();
        if (!complete || !fallback || code.empty() || code.size() != source.size() ||
            !std::equal(code.begin(), code.end(), source.begin())) return false;
        std::array<std::uint64_t, MaxBatchWords> addresses{};
        std::array<std::uint32_t, MaxBatchWords> current{};
        for (std::size_t first = 0; first < words.size(); first += MaxBatchWords) {
            const auto count = std::min(MaxBatchWords, words.size() - first);
            for (std::size_t i = 0; i < count; ++i) addresses[i] = words[first + i].address;
            if (!read(context, addresses.data(), current.data(), count))
                return Matches(source, fallback, context);
            for (std::size_t i = 0; i < count; ++i)
                if (current[i] != words[first + i].value) return false;
        }
        return true;
    }
#endif
    bool Complete() const { return complete; }
    std::size_t Size() const { return words.size(); }
};
}
