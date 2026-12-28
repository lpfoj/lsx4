// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
namespace Lsx4::Ps5Desktop {
using Gen5ShaderReadEpochBegin = bool (*)(void*);
using Gen5ShaderReadEpochEnd = void (*)(void*);
class Gen5ShaderReadEpochScope {
    void* context_{};
    void (*end_)(void*){};
public:
    Gen5ShaderReadEpochScope(void* context, bool (*begin)(void*), void (*end)(void*)) {
        if (context && begin && end && begin(context)) { context_ = context; end_ = end; }
    }
    ~Gen5ShaderReadEpochScope() { if (context_) end_(context_); }
    Gen5ShaderReadEpochScope(const Gen5ShaderReadEpochScope&) = delete;
    Gen5ShaderReadEpochScope& operator=(const Gen5ShaderReadEpochScope&) = delete;
};
}
#endif
