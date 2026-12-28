// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#if defined(LSX4_PS5_DESKTOP_PATH)
#include <cstdint>
#include <string_view>

namespace Lsx4::Ps5Desktop {



enum class FexPureRaxHle : std::uint8_t {
    None, TscFrequency, ReadTsc, ProcessMicroseconds, ProcessCounter,
    CounterFrequency, ThreadId, PthreadSelf,
};

constexpr FexPureRaxHle ClassifyFexPureRaxHle(std::string_view nid) noexcept {
    if (nid == "1j3S3n-tTW4") return FexPureRaxHle::TscFrequency;
    if (nid == "-2IRUCO--PM") return FexPureRaxHle::ReadTsc;
    if (nid == "4J2sUJmuHZQ") return FexPureRaxHle::ProcessMicroseconds;
    if (nid == "fgxnMeTNUtY") return FexPureRaxHle::ProcessCounter;
    if (nid == "BNowx2l588E") return FexPureRaxHle::CounterFrequency;
    if (nid == "EI-5-jlq2dE" || nid == "3eqs37G74-s") return FexPureRaxHle::ThreadId;
    if (nid == "aI+OeCz8xrQ" || nid == "EotR8a3ASf4") return FexPureRaxHle::PthreadSelf;


    return FexPureRaxHle::None;
}

}
#endif
