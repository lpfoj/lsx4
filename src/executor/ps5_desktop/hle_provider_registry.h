// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <cstdint>
#include <string_view>

#include "ps5_desktop/nextgen_loader.h"

namespace Lsx4::Ps5Desktop {






// and the explicit libSce-prefixed spelling equivalence. Upstream license: GPL-2.0.







enum class Ps5HleProvider : std::uint8_t {
    Kernel, Posix, Fiber, UserService, AudioOut, Graphics5, Graphics5Driver, VideoOut,
    LibcInternal, Libc, Pad, Ampr, Font, FontFt, AudioOut2
};

struct Ps5HleProviderIdentity {
    Ps5HleProvider provider;
    std::string_view module;
    std::string_view module_alias;
    std::string_view library;
    std::string_view library_alias;
    std::uint16_t module_version;
    std::uint16_t library_version;
};



inline constexpr Ps5HleProviderIdentity KnownPs5HleProviders[] = {
    {Ps5HleProvider::Font, "Font", "libSceFont", "Font", "libSceFont", 0x0101, 1},
    {Ps5HleProvider::FontFt, "FontFt", "libSceFontFt", "FontFt", "libSceFontFt", 0x0101, 1},
    {Ps5HleProvider::Libc, "libc", "", "libc", "", 0x0101, 1},
    {Ps5HleProvider::LibcInternal, "LibcInternal", "libSceLibcInternal", "LibcInternal", "libSceLibcInternal", 0x0101, 1},
    {Ps5HleProvider::Kernel, "libkernel", "", "libkernel", "", 0x0101, 1},
    {Ps5HleProvider::Posix, "libkernel", "", "Posix", "libScePosix", 0x0101, 1},
    {Ps5HleProvider::Fiber, "Fiber", "libSceFiber", "Fiber", "libSceFiber", 0x0101, 1},
    {Ps5HleProvider::UserService, "UserService", "libSceUserService", "UserService", "libSceUserService", 0x0101, 1},
    {Ps5HleProvider::Pad, "Pad", "libScePad", "Pad", "libScePad", 0x0101, 1},
    {Ps5HleProvider::Ampr, "Ampr", "libSceAmpr", "Ampr", "libSceAmpr", 0x0101, 1},
    {Ps5HleProvider::AudioOut, "AudioOut", "libSceAudioOut", "AudioOut", "libSceAudioOut", 0x0101, 1},


    {Ps5HleProvider::AudioOut2, "AudioOut", "libSceAudioOut", "AudioOut2", "libSceAudioOut2", 0x0101, 1},
    {Ps5HleProvider::Graphics5, "Graphics5", "libSceGraphics5", "Graphics5", "libSceGraphics5", 0x0101, 1},
    {Ps5HleProvider::Graphics5Driver, "Graphics5Driver", "libSceGraphics5Driver", "Graphics5Driver", "libSceGraphics5Driver", 0x0101, 1},





    {Ps5HleProvider::Graphics5, "libSceAgc", "", "libSceAgc", "", 0x0101, 1},
    {Ps5HleProvider::Graphics5Driver, "libSceAgcDriver", "", "libSceAgcDriver", "", 0x0101, 1},
    {Ps5HleProvider::VideoOut, "VideoOut", "libSceVideoOut", "VideoOut", "libSceVideoOut", 0x0101, 1},
};

struct Ps5HleProviderImport {
    std::string_view nid;
    Ps5HleProvider provider;
};

inline constexpr Ps5HleProviderImport KnownPs5HleProviderImports[] = {
    {"g2tViFIohHE", Ps5HleProvider::AudioOut2},
    {"pDmme7Bgm6E", Ps5HleProvider::AudioOut2},
    {"t5YrizufpQc", Ps5HleProvider::AudioOut2},
    {"0x6o1VVAYSY", Ps5HleProvider::AudioOut2},
    {"on6ZH7Abo10", Ps5HleProvider::AudioOut2},
    {"4dq2rblWlg0", Ps5HleProvider::AudioOut2},
    {"PE2zHMqLSHs", Ps5HleProvider::AudioOut2},
    {"aII9h5nli9U", Ps5HleProvider::AudioOut2},
    {"R7d0F1g2qsU", Ps5HleProvider::AudioOut2},
    {"JK2wamZPzwM", Ps5HleProvider::AudioOut2},
    {"cd+Rtw+D1x8", Ps5HleProvider::AudioOut2},
    {"8XTArSPyWHk", Ps5HleProvider::AudioOut2},
    {"gatEUKG+Ea4", Ps5HleProvider::AudioOut2},
    {"bkBN+CMLwRc", Ps5HleProvider::AudioOut2},
    {"xywYcRB7nbQ", Ps5HleProvider::AudioOut2},
    {"IaZXJ9M79uo", Ps5HleProvider::AudioOut2},
    {"DImz2Ft9E2g", Ps5HleProvider::AudioOut2},
    {"pDuPEf3m4fI", Ps5HleProvider::Posix},
    {"cDW233RAwWo", Ps5HleProvider::Posix},
    {"YCV5dGGBcCo", Ps5HleProvider::Posix},
    {"WBWzsRifCEA", Ps5HleProvider::Posix},
    {"4SbrhCozqQU", Ps5HleProvider::Posix},
    {"w5IHyvahg-o", Ps5HleProvider::Posix},
    {"IKP8typ0QUk", Ps5HleProvider::Posix},
    {"Bq+LRV-N6Hk", Ps5HleProvider::Posix},
    {"geDaqgH9lTg", Ps5HleProvider::Kernel},
    {"PrdHuuDekhY", Ps5HleProvider::Kernel},
    {"+BzXYkqYeLE", Ps5HleProvider::Kernel},
    {"eoht7mQOCmo", Ps5HleProvider::Kernel},
    {"mqULNdimTn0", Ps5HleProvider::Posix},
    {"6BpEZuDT7YI", Ps5HleProvider::Posix},
    {"WrOLvHU0yQM", Ps5HleProvider::Posix},
    {"0-KXaS70xy4", Ps5HleProvider::Posix},

    {"6ULAa0fq4jA", Ps5HleProvider::Kernel},
    {"BB+kb08Tl9A", Ps5HleProvider::Kernel},
    {"Ox9i0c7L5w0", Ps5HleProvider::Kernel},
    {"mqdNorrB+gI", Ps5HleProvider::Kernel},
    {"bIHoZCTomsI", Ps5HleProvider::Kernel},
    {"+L98PIbGttk", Ps5HleProvider::Kernel},
    {"yOfGg-I1ZII", Ps5HleProvider::Kernel},
    {"i2ifZ3fS2fo", Ps5HleProvider::Kernel},
    {"h-OifiouBd8", Ps5HleProvider::Kernel},
    {"ytQULN-nhL4", Ps5HleProvider::Kernel},
    {"iGjsr1WAtI0", Ps5HleProvider::Kernel},
    {"sIlRvQqsN2Y", Ps5HleProvider::Kernel},
    {"EgmLo6EWgso", Ps5HleProvider::Kernel},
    {"xFebsA4YsFI", Ps5HleProvider::Kernel},
    {"qsdmgXjqSgk", Ps5HleProvider::Kernel},
    {"1471ajPzxh0", Ps5HleProvider::Posix},
    {"sIlRvQqsN2Y", Ps5HleProvider::Posix},
    {"SFxTMOfuCkE", Ps5HleProvider::Posix},
    {"XhWHn6P5R7U", Ps5HleProvider::Posix},


    {"whrS4oksXc4", Ps5HleProvider::Font},
    {"h6hIgxXEiEc", Ps5HleProvider::Font},
    {"oM+XCzVG3oM", Ps5HleProvider::FontFt},
    {"Xx974EW-QFY", Ps5HleProvider::FontFt},
    {"nWrfPI4Okmg", Ps5HleProvider::Font},
    {"n590hj5Oe-k", Ps5HleProvider::Font},
    {"FXP359ygujs", Ps5HleProvider::Font},
    {"WaSFJoRWXaI", Ps5HleProvider::Font},
    {"exAxkyVLt0s", Ps5HleProvider::Font},
    {"SsRbbCiWoGw", Ps5HleProvider::Font},
    {"mz2iTY0MK4A", Ps5HleProvider::Font},
    {"KXUpebrFk1U", Ps5HleProvider::Font},
    {"cKYtVmeSTcw", Ps5HleProvider::Font},
    {"JzCH3SCFnAU", Ps5HleProvider::Font},
    {"vzHs3C8lWJk", Ps5HleProvider::Font},
    {"3OdRkSjOcog", Ps5HleProvider::Font},
    {"1QjhKxrsOB8", Ps5HleProvider::Font},
    {"Z2cdsqJH+5k", Ps5HleProvider::Font},
    {"N1EBMeGhf7E", Ps5HleProvider::Font},
    {"6vGCkkQJOcI", Ps5HleProvider::Font},
    {"8h-SOB-asgk", Ps5HleProvider::Font},
    {"imxVx8lm+KM", Ps5HleProvider::Font},
    {"3BrWWFU+4ts", Ps5HleProvider::Font},
    {"L97d+3OgMlE", Ps5HleProvider::Font},
    {"IQtleGLL5pQ", Ps5HleProvider::Font},
    {"gdUCnU0gHdI", Ps5HleProvider::Font},
    {"vRxf4d0ulPs", Ps5HleProvider::Font},
    {"3G4zhgKuxE8", Ps5HleProvider::Font},
    {"kAenWy1Zw5o", Ps5HleProvider::Font},
    {"i6UNdSig1uE", Ps5HleProvider::Font},
    {"DLfoNxTFNVk", Ps5HleProvider::Ampr},
    {"V7GQTEeUfhw", Ps5HleProvider::Ampr},
    {"cQb8Zr8Q0Y0", Ps5HleProvider::Ampr},
    {"jK+yuYCI7MA", Ps5HleProvider::Ampr},
    {"mQ16-QdKv7k", Ps5HleProvider::Ampr},
    {"mZSbNJVJpV8", Ps5HleProvider::Ampr},
    {"Jg-AgkdJHkk", Ps5HleProvider::Ampr},
    {"BVmR1H8l+XI", Ps5HleProvider::Ampr},
    {"YPxkUDhgoNI", Ps5HleProvider::Ampr},
    {"qesF88X4DRg", Ps5HleProvider::Ampr},
    {"7nXGDGMXSqo", Ps5HleProvider::Ampr},
    {"DXmgc5op8Yw", Ps5HleProvider::Ampr},
    {"8aI7R7WaOlc", Ps5HleProvider::Ampr},
    {"a8uLzYY--tM", Ps5HleProvider::Ampr},
    {"Qs1xtplKo0U", Ps5HleProvider::Ampr},
    {"GuchCTefuZw", Ps5HleProvider::Ampr},
    {"N-FSPA4S3nI", Ps5HleProvider::Ampr},
    {"ULvXMDz56po", Ps5HleProvider::Ampr},
    {"baQO9ez2gL4", Ps5HleProvider::Ampr},
    {"tZDDEo2tE5k", Ps5HleProvider::Ampr},
    {"GnxKOHEawhk", Ps5HleProvider::Ampr},
    {"gzndltBEzWc", Ps5HleProvider::Ampr},
    {"JEVYGhDc97M", Ps5HleProvider::Ampr},
    {"ojBkmG7+CgE", Ps5HleProvider::Ampr},
    {"8TBE+9XCZbI", Ps5HleProvider::Ampr},
    {"kOfZlhbVAkc", Ps5HleProvider::Ampr},
    {"M-VFI2DJWQA", Ps5HleProvider::Ampr},
    {"lwS-7y3jcBI", Ps5HleProvider::Ampr},
    {"NnKhlMJtIsI", Ps5HleProvider::Ampr},
    {"OJf3vCckPAM", Ps5HleProvider::Ampr},
    {"HXymib4T8gc", Ps5HleProvider::Ampr},
    {"vWU-odnS+fU", Ps5HleProvider::Ampr},
    {"6hbai6KIXkk", Ps5HleProvider::Ampr},
    {"m+fYyX8oFqw", Ps5HleProvider::Ampr},
    {"ZFDZoN9IbVU", Ps5HleProvider::Ampr},
    {"KUjtdPZJo5I", Ps5HleProvider::Ampr},
    {"Ayg6PIon2wA", Ps5HleProvider::Ampr},
    {"aesyjrHVWy4", Ps5HleProvider::LibcInternal},
    {"Ovb2dSJOAuE", Ps5HleProvider::LibcInternal},


    {"aesyjrHVWy4", Ps5HleProvider::Libc},
    {"Ovb2dSJOAuE", Ps5HleProvider::Libc},



    {"xeYO4u7uyJ0", Ps5HleProvider::Libc},
    {"rQFVBXp-Cxg", Ps5HleProvider::Libc},
    {"Qazy8LmXTvw", Ps5HleProvider::Libc},
    {"uodLYyUip20", Ps5HleProvider::Libc},
    {"lbB+UlZqVG0", Ps5HleProvider::Libc},
    {"KdP-nULpuGw", Ps5HleProvider::Libc},
    {"LxcEU+ICu8U", Ps5HleProvider::Libc},
    {"AHxyhN96dy4", Ps5HleProvider::Libc},
    {"St9nbxSoezk", Ps5HleProvider::Libc},
    {"AEuF3F2f8TA", Ps5HleProvider::Libc},
    {"8Q60JLJ6Rv4", Ps5HleProvider::Libc},
    {"-LFO7jhD5CE", Ps5HleProvider::Libc},
    {"MpxhMh8QFro", Ps5HleProvider::Libc},
    {"MUjC4lbHrK4", Ps5HleProvider::Libc},

    {"1G3lF1Gg1k8", Ps5HleProvider::Kernel},
    {"UK2Tl2DWUns", Ps5HleProvider::Kernel},
    {"Cg4srZ6TKbU", Ps5HleProvider::Kernel},
    {"+r3rMFwItV4", Ps5HleProvider::Kernel},
    {"4wSze92BhLI", Ps5HleProvider::Kernel},
    {"eV9wAD2riIA", Ps5HleProvider::Kernel},
    {"kBwCPsYX-m4", Ps5HleProvider::Kernel},
    {"mL8NDH86iQI", Ps5HleProvider::Kernel},
    {"IWIBBdTHit4", Ps5HleProvider::Kernel},
    {"pO96TwzOm5E", Ps5HleProvider::Kernel},
    {"C0f7TJcbfac", Ps5HleProvider::Kernel},
    {"rTXw65xmLIA", Ps5HleProvider::Kernel},
    {"B+vc2AO2Zrc", Ps5HleProvider::Kernel},
    {"7oxv3PPCumo", Ps5HleProvider::Kernel},
    {"L-Q3LEjIbgA", Ps5HleProvider::Kernel},
    {"NcaWUxfMNIQ", Ps5HleProvider::Kernel},
    {"jh+8XiK4LeE", Ps5HleProvider::Kernel},
    {"aNz11fnnzi4", Ps5HleProvider::Kernel},
    {"2SKEx6bSq-4", Ps5HleProvider::Kernel},
    {"D0OdFMjp46I", Ps5HleProvider::Kernel},
    {"fzyMKs9kim0", Ps5HleProvider::Kernel},
    {"PZku4ZrXJqg", Ps5HleProvider::Kernel},
    {"7uhBFWRAS60", Ps5HleProvider::Kernel},
    {"BpFoboUJoZU", Ps5HleProvider::Kernel},
    {"8mql9OcQnd4", Ps5HleProvider::Kernel},
    {"9lvj5DjHZiA", Ps5HleProvider::Kernel},
    {"JTvBflhYazQ", Ps5HleProvider::Kernel},
    {"IOnSvHzqu6A", Ps5HleProvider::Kernel},
    {"188x57JYp0g", Ps5HleProvider::Kernel},
    {"R1Jvn8bSCW8", Ps5HleProvider::Kernel},
    {"Zxa0VhQVTsk", Ps5HleProvider::Kernel},
    {"12wOHk8ywb0", Ps5HleProvider::Kernel},
    {"4czppHBiriw", Ps5HleProvider::Kernel},
    {"4DM06U2BNEY", Ps5HleProvider::Kernel},
    {"9UK1vLZQft4", Ps5HleProvider::Kernel},
    {"tn3VlD0hG60", Ps5HleProvider::Kernel},
    {"2Of0f+3mhhE", Ps5HleProvider::Kernel},
    {"cmo1RIYva9o", Ps5HleProvider::Kernel},
    {"upoVrzMHFeE", Ps5HleProvider::Kernel},
    {"aI+OeCz8xrQ", Ps5HleProvider::Kernel},
    {"EotR8a3ASf4", Ps5HleProvider::Kernel},
    {"6UgtwV+0zb4", Ps5HleProvider::Kernel},
    {"3PtV6p3QNX4", Ps5HleProvider::Kernel},
    {"3kg7rT0NQIs", Ps5HleProvider::Kernel},
    {"1tKyG7RlMJo", Ps5HleProvider::Kernel},
    {"W0Hpm2X0uPE", Ps5HleProvider::Kernel},
    {"2Tb92quprl0", Ps5HleProvider::Kernel},
    {"0TyVk4MSLt0", Ps5HleProvider::Kernel},
    {"g+PZd2hiacg", Ps5HleProvider::Kernel},
    {"RXXqi4CtF8w", Ps5HleProvider::Kernel},
    {"WKAXJ4XBPQ4", Ps5HleProvider::Kernel},
    {"JGgj7Uvrl+A", Ps5HleProvider::Kernel},
    {"kDh-NfxgMtE", Ps5HleProvider::Kernel},
    {"2MOy+rUfuhQ", Ps5HleProvider::Kernel},
    {"BmMjYxmew1w", Ps5HleProvider::Kernel},
    {"27bAgiJmOh0", Ps5HleProvider::Kernel},
    {"QBi7HCK03hw", Ps5HleProvider::Kernel},
    {"ejekcaNQNq0", Ps5HleProvider::Kernel},
    {"n88vx3C5nW8", Ps5HleProvider::Kernel},
    {"-2IRUCO--PM", Ps5HleProvider::Kernel},
    {"1j3S3n-tTW4", Ps5HleProvider::Kernel},
    {"4J2sUJmuHZQ", Ps5HleProvider::Kernel},
    {"BNowx2l588E", Ps5HleProvider::Kernel},
    {"fgxnMeTNUtY", Ps5HleProvider::Kernel},
    {"7H0iTOciTLo", Ps5HleProvider::Kernel},
    {"2Z+PpY6CaJg", Ps5HleProvider::Kernel},
    {"mkx2fVhNMsg", Ps5HleProvider::Kernel},
    {"Op8TBGY5KHg", Ps5HleProvider::Kernel},
    {"1jfXLRVzisc", Ps5HleProvider::Kernel},
    {"QvsZxomvUHs", Ps5HleProvider::Kernel},
    {"6Z83sYWFlA8", Ps5HleProvider::Kernel},
    {"959qrazPIrg", Ps5HleProvider::Kernel},
    {"9BcDykPmo1I", Ps5HleProvider::Kernel},
    {"f7KBOafysXo", Ps5HleProvider::Kernel},
    {"RpQJJVKTiFM", Ps5HleProvider::Kernel},
    {"FxVZqBAA7ks", Ps5HleProvider::Kernel},
    {"lLMT9vJAck0", Ps5HleProvider::Kernel},
    {"vNe1w4diLCs", Ps5HleProvider::Kernel},

    {"lLMT9vJAck0", Ps5HleProvider::Posix},
    {"n88vx3C5nW8", Ps5HleProvider::Posix},
    {"NhpspxdjEKU", Ps5HleProvider::Posix},
    {"yS8U2TGCe1A", Ps5HleProvider::Posix},
    {"OxhIB8LB-PQ", Ps5HleProvider::Posix},
    {"Jmi+9w9u0E4", Ps5HleProvider::Posix},
    {"FJrT5LuUBAU", Ps5HleProvider::Posix},
    {"EotR8a3ASf4", Ps5HleProvider::Posix},
    {"7Xl257M4VNI", Ps5HleProvider::Posix},
    {"7H0iTOciTLo", Ps5HleProvider::Posix},
    {"K-jXhbt2gn4", Ps5HleProvider::Posix},
    {"2Z+PpY6CaJg", Ps5HleProvider::Posix},
    {"ttHNfU+qDBU", Ps5HleProvider::Posix},
    {"ltCfaGr2JGE", Ps5HleProvider::Posix},
    {"mkx2fVhNMsg", Ps5HleProvider::Posix},
    {"2MOy+rUfuhQ", Ps5HleProvider::Posix},
    {"Op8TBGY5KHg", Ps5HleProvider::Posix},

    {"hVYD7Ou2pCQ", Ps5HleProvider::Fiber},
    {"7+OJIpko9RY", Ps5HleProvider::Fiber},
    {"asjUJJ+aa8s", Ps5HleProvider::Fiber},
    {"JeNX5F-NzQU", Ps5HleProvider::Fiber},
    {"a0LLrZWac0M", Ps5HleProvider::Fiber},
    {"PFT2S-tJ7Uk", Ps5HleProvider::Fiber},
    {"p+zLIOg27zU", Ps5HleProvider::Fiber},
    {"B0ZX2hx9DMw", Ps5HleProvider::Fiber},
    {"avfGJ94g36Q", Ps5HleProvider::Fiber},
    {"ZqhZFuzKT6U", Ps5HleProvider::Fiber},
    {"uq2Y5BFz0PE", Ps5HleProvider::Fiber},
    {"JzyT91ucGDc", Ps5HleProvider::Fiber},

    {"j3YMu1MVNNo", Ps5HleProvider::UserService},
    {"az-0R6eviZ0", Ps5HleProvider::UserService},
    {"1xxcMiGu2fo", Ps5HleProvider::UserService},
    {"-sD02mFDBh4", Ps5HleProvider::UserService},
    {"CdWp0oHWGr0", Ps5HleProvider::UserService},
    {"yH17Q6NWtVg", Ps5HleProvider::UserService},
    {"fPhymKNvK-A", Ps5HleProvider::UserService},
    {"bwFjS+bX9mA", Ps5HleProvider::UserService},
    {"qbwy0Ub8b3M", Ps5HleProvider::UserService},
    {"qWYHOFwqCxY", Ps5HleProvider::UserService},
    {"-3Y5GO+-i78", Ps5HleProvider::UserService},
    {"rnEhHqG-4xo", Ps5HleProvider::UserService},
    {"ZKJtxdgvzwg", Ps5HleProvider::UserService},
    {"hD-H81EN9Vg", Ps5HleProvider::UserService},
    {"O6IW1-Dwm-w", Ps5HleProvider::UserService},

    {"hv1luiJrqQM", Ps5HleProvider::Pad},
    {"YndgXqQVV7c", Ps5HleProvider::Pad},
    {"q1cHNfGycLI", Ps5HleProvider::Pad},
    {"AcslpN1jHR8", Ps5HleProvider::Pad},
    {"IHPqcbc0zCA", Ps5HleProvider::Pad},
    {"fCWdlnmB1Ks", Ps5HleProvider::Pad},
    {"gjP9-KQzoUk", Ps5HleProvider::Pad},

    {"JfEPXVxhFqA", Ps5HleProvider::AudioOut},
    {"ekNvsT22rsY", Ps5HleProvider::AudioOut},
    {"b+uAV89IlxE", Ps5HleProvider::AudioOut},
    {"QOQtbeDqsT4", Ps5HleProvider::AudioOut},
    {"s1--uE9mBFw", Ps5HleProvider::AudioOut},

    {"whb1RL7K4Ss", Ps5HleProvider::Graphics5},
    {"nCUgItdN2ms", Ps5HleProvider::Graphics5},
    {"fRG-JOH5+sI", Ps5HleProvider::Graphics5},
    {"23LRUSvYu1M", Ps5HleProvider::Graphics5},
    {"2JtWUUiYBXs", Ps5HleProvider::Graphics5},
    {"wRbq6ZjNop4", Ps5HleProvider::Graphics5},
    {"f3dg2CSgRKY", Ps5HleProvider::Graphics5},
    {"vcmNN+AAXnY", Ps5HleProvider::Graphics5},
    {"Qrj4c+61z4A", Ps5HleProvider::Graphics5},
    {"6lNcCp+fxi4", Ps5HleProvider::Graphics5},
    {"d-6uF9sZDIU", Ps5HleProvider::Graphics5},
    {"z2duB-hHQSM", Ps5HleProvider::Graphics5},
    {"vRoArM9zaIk", Ps5HleProvider::Graphics5},
    {"D9sr1xGUriE", Ps5HleProvider::Graphics5},
    {"HV4j+E0MBHE", Ps5HleProvider::Graphics5},
    {"dbOlWdppb4o", Ps5HleProvider::Graphics5},
    {"V++UgBtQhn0", Ps5HleProvider::Graphics5},
    {"qj7QZpgr9Uw", Ps5HleProvider::Graphics5},
    {"LtTouSCZjHM", Ps5HleProvider::Graphics5},
    {"k3GhuSNmBLU", Ps5HleProvider::Graphics5},
    {"n2fD4A+pb+g", Ps5HleProvider::Graphics5},
    {"UZbQjYAwwXM", Ps5HleProvider::Graphics5},
    {"wr23dPKyWc0", Ps5HleProvider::Graphics5},
    {"JrtiDtKeS38", Ps5HleProvider::Graphics5},
    {"-RnpfpxIhec", Ps5HleProvider::Graphics5},
    {"cFazmnXpJOE", Ps5HleProvider::Graphics5},
    {"KT-hTp-Ch14", Ps5HleProvider::Graphics5},
    {"htn36gPnBk4", Ps5HleProvider::Graphics5},
    {"j3EtxFkSIhQ", Ps5HleProvider::Graphics5},
    {"eZ4+17OQz4Q", Ps5HleProvider::Graphics5},
    {"TRO721eVt4g", Ps5HleProvider::Graphics5},
    {"MWiElSNE8j8", Ps5HleProvider::Graphics5},
    {"ZvwO9euwYzc", Ps5HleProvider::Graphics5},
    {"-HOOCn0JY48", Ps5HleProvider::Graphics5},
    {"hvUfkUIQcOE", Ps5HleProvider::Graphics5},
    {"nNlUtdDDvZ0", Ps5HleProvider::Graphics5},
    {"GIIW2J37e70", Ps5HleProvider::Graphics5},
    {"l4fM9K-Lyks", Ps5HleProvider::Graphics5},
    {"8N2tmT3jmC8", Ps5HleProvider::Graphics5},
    {"tSBxhAPyytQ", Ps5HleProvider::Graphics5},
    {"Yw0jKSqop+E", Ps5HleProvider::Graphics5},
    {"B+aG9DUnTKA", Ps5HleProvider::Graphics5},
    {"RmaJwLtc8rY", Ps5HleProvider::Graphics5},
    {"CtB+A9-VxO0", Ps5HleProvider::Graphics5},
    {"aJf+j5yntiU", Ps5HleProvider::Graphics5},
    {"57labkp+rSQ", Ps5HleProvider::Graphics5},
    {"WmAc2MEj6Io", Ps5HleProvider::Graphics5},
    {"IxYiarKlXxM", Ps5HleProvider::Graphics5},
    {"cdDRpqcFGbU", Ps5HleProvider::Graphics5},
    {"i1jyy49AjXU", Ps5HleProvider::Graphics5},
    {"vuSXe69VILM", Ps5HleProvider::Graphics5},
    {"VmW0Tdpy420", Ps5HleProvider::Graphics5},
    {"H7uZqCoNuWk", Ps5HleProvider::Graphics5},
    {"3KDcnM3lrcU", Ps5HleProvider::Graphics5},
    {"0fWWK5uG9rQ", Ps5HleProvider::Graphics5},
    {"YUeqkyT7mEQ", Ps5HleProvider::Graphics5},

    {"UglJIZjGssM", Ps5HleProvider::Graphics5Driver},
    {"gSRnr79F8tQ", Ps5HleProvider::Graphics5Driver},

    {"Up36PTk687E", Ps5HleProvider::VideoOut},
    {"PjS5uASwcV8", Ps5HleProvider::VideoOut},
    {"rKBUtgRrtbk", Ps5HleProvider::VideoOut},
    {"N5KDtkIjjJ4", Ps5HleProvider::VideoOut},
    {"CBiu4mCE1DA", Ps5HleProvider::VideoOut},
    {"HXzjK9yI30k", Ps5HleProvider::VideoOut},
    {"Xru92wHJRmg", Ps5HleProvider::VideoOut},
    {"U46NwOiJpys", Ps5HleProvider::VideoOut},
    {"SbU3dwp80lQ", Ps5HleProvider::VideoOut},
    {"zgXifHT9ErY", Ps5HleProvider::VideoOut},
    {"1FZBKy8HeNU", Ps5HleProvider::VideoOut},
    {"j6RaAUlaLv0", Ps5HleProvider::VideoOut},
    {"utPrVdxio-8", Ps5HleProvider::VideoOut},
};



inline bool IsKnownPs5HleProviderImport(
    std::string_view nid,
    const Funnel::Ps5Desktop::LoaderSymbolScope& scope,
    std::uint32_t flags) {
    using namespace Funnel::Ps5Desktop;
    constexpr auto Modifiers = LoaderImportWeak | LoaderImportRebind;
    if ((flags & ~Modifiers) != LoaderImportFunction ||
        scope.module.empty() || scope.library.empty()) {
        return false;
    }
    for (const auto& provider : KnownPs5HleProviders) {
        const bool module_matches = scope.module == provider.module ||
            (!provider.module_alias.empty() && scope.module == provider.module_alias);
        const bool library_matches = scope.library == provider.library ||
            (!provider.library_alias.empty() && scope.library == provider.library_alias);
        if (!module_matches || !library_matches ||
            scope.module_version != provider.module_version ||
            scope.library_version != provider.library_version) {
            continue;
        }
        for (const auto& entry : KnownPs5HleProviderImports) {
            if (entry.provider == provider.provider && entry.nid == nid) {
                return true;
            }
        }
    }
    return false;
}

}
