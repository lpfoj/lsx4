// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cstdarg>
#include <cstdio>
#include <mutex>

namespace Common {

// Opt-in diagnostic sink for devices that suppress logcat. Never overwrites an
// existing capture; at most 128 bounded records plus the completion footer.
class BoundedDiagnosticFile {
public:
    ~BoundedDiagnosticFile() { End(); }
    bool Begin(const char* path) {
        std::scoped_lock lock{mutex};
        if (file) return false;
        file = std::fopen(path, "wbx");
        records = 0;
        return file != nullptr;
    }
    void Write(const char* format, ...) {
        std::scoped_lock lock{mutex};
        if (!file || records >= 128) return;
        char line[2048]{};
        va_list args;
        va_start(args, format);
        const int length = std::vsnprintf(line, sizeof(line), format, args);
        va_end(args);
        if (length < 0) return;
        ++records;
        std::fputs(line, file);
        std::fputc('\n', file);
        std::fflush(file);
    }
    void End(bool completed = false) {
        std::scoped_lock lock{mutex};
        if (!file) return;
        std::fprintf(file, "END completed=%u records=%u\n", completed ? 1u : 0u, records);
        std::fclose(file);
        file = nullptr;
    }
private:
    std::mutex mutex;
    std::FILE* file{};
    unsigned records{};
};

} // namespace Common
