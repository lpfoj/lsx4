// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <span>
#include <string_view>
#include "ps5_desktop/nextgen_loader.h"

namespace Lsx4::Ps5Desktop {
enum class ScopedExportStatus { Missing, Found, Ambiguous };
struct ScopedExportMatch {
    ScopedExportStatus status{ScopedExportStatus::Missing};
    const Funnel::Ps5Desktop::LoadedSymbol* symbol{};
};

inline ScopedExportMatch FindScopedGuestExport(
    const std::span<const Funnel::Ps5Desktop::LoadedSymbol> exports,
    const std::string_view name,
    const Funnel::Ps5Desktop::LoaderSymbolScope& scope,
    const std::uint32_t flags) {
    using namespace Funnel::Ps5Desktop;
    ScopedExportMatch result;
    constexpr auto known_flags = LoaderImportFunction | LoaderImportData |
        LoaderImportTls | LoaderImportWeak | LoaderImportRebind;
    if (name.empty() || scope.module.empty() || scope.library.empty() ||
        (flags & ~known_flags) != 0) {
        return result;
    }
    const auto kind = flags & (LoaderImportFunction | LoaderImportData | LoaderImportTls);
    if (kind != LoaderImportFunction && kind != LoaderImportData) {

        return result;
    }
    for (const auto& candidate : exports) {
        if (candidate.name != name || candidate.scope != scope ||
            candidate.kind != kind) {
            continue;
        }
        if (result.symbol != nullptr &&
            (candidate.address != result.symbol->address ||
             candidate.size != result.symbol->size)) {
            return {ScopedExportStatus::Ambiguous, nullptr};
        }
        result = {ScopedExportStatus::Found, &candidate};
    }
    return result;
}

inline ScopedExportMatch FindScopedTlsExport(
    const std::span<const Funnel::Ps5Desktop::LoadedSymbol> exports,
    const std::string_view name,
    const Funnel::Ps5Desktop::LoaderSymbolScope& scope,
    const std::uint32_t flags) {
    using namespace Funnel::Ps5Desktop;
    ScopedExportMatch result;
    if (name.empty() || scope.module.empty() || scope.library.empty() ||
        (flags & ~(LoaderImportTls | LoaderImportWeak | LoaderImportRebind)) != 0 ||
        (flags & LoaderImportTls) == 0) {
        return result;
    }
    for (const auto& candidate : exports) {
        if (candidate.name != name || candidate.scope != scope ||
            candidate.kind != LoaderImportTls) continue;
        if (result.symbol != nullptr && candidate.tls != result.symbol->tls) {
            return {ScopedExportStatus::Ambiguous, nullptr};
        }
        result = {ScopedExportStatus::Found, &candidate};
    }
    return result;
}

inline bool HasUnresolvedStrongScopedImports(
    const Funnel::Ps5Desktop::LoadedImage& image) {
    for (const auto& import : image.deferred_imports) {
        if ((!import.scope.module.empty() || !import.scope.library.empty()) &&
            ((import.flags & Funnel::Ps5Desktop::LoaderImportWeak) == 0 ||
             (import.flags & Funnel::Ps5Desktop::LoaderImportTls) != 0)) {


            return true;
        }
    }
    return false;
}
}
