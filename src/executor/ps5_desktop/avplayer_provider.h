// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "avplayer_guest_io.h"
#include <string_view>

namespace Lsx4::Ps5Desktop::AvPlayer {



bool IsSymbol(std::string_view symbol);

void ConfigureDiagnostics(std::string_view root);
bool Dispatch(std::string_view symbol, std::span<const std::uint64_t> args,
              std::uint64_t& result, const GuestAccess& access);


void Reset();
}
