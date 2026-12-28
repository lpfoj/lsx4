// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

namespace Lsx4::Ps5Desktop {



constexpr bool Gen5PreferCachedHostBuffer(bool native, bool baseline,
                                         bool cached_upload_candidate) {
    return baseline || (native && cached_upload_candidate);
}
}
