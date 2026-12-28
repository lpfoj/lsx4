// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <optional>
#include <string>
#include <string_view>

namespace Lsx4::Ps5Desktop {
inline bool Gen5FexSonsProfile(const std::filesystem::path& root) {
    auto* file = std::fopen((root/"runtime-config/android-cpu-tuning-v1.ini").string().c_str(), "rb");
    if (!file) return false;
    char first[96]{}, second[96]{};
    const bool read = std::fgets(first, sizeof(first), file) && std::fgets(second, sizeof(second), file);
    std::fclose(file);
    const auto line = [](const char* value) {
        std::string_view text{value};
        if (!text.empty() && text.back() == '\n') text.remove_suffix(1);
        if (!text.empty() && text.back() == '\r') text.remove_suffix(1);
        return text;
    };
    return read && line(first) == "# LSX4 Android CPU tuning v1" &&
        line(second) == "# title_id=PPSA28997";
}

#if defined(__ANDROID__)
class Gen5FexMemoryTrialEnvironment {
    static constexpr const char* Name = "LSX4_PS5_SCALAR_TSO_TRIAL";
    std::optional<std::string> previous_;
    bool ready_{};
public:
    explicit Gen5FexMemoryTrialEnvironment(bool selected) {
        if (const auto* value = std::getenv(Name)) previous_ = value;
        ready_ = ::setenv(Name, selected ? "1" : "0", 1) == 0;
    }
    ~Gen5FexMemoryTrialEnvironment() {
        if (!ready_) return;
        if (previous_) (void)::setenv(Name, previous_->c_str(), 1);
        else (void)::unsetenv(Name);
    }
    bool Ready() const noexcept { return ready_; }
    Gen5FexMemoryTrialEnvironment(const Gen5FexMemoryTrialEnvironment&) = delete;
    Gen5FexMemoryTrialEnvironment& operator=(const Gen5FexMemoryTrialEnvironment&) = delete;
};
#endif
}
#endif
