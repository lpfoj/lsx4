// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <cstdint>
#include <span>
#include <string>
#include <vector>

namespace Funnel::Ps5Desktop {

inline constexpr std::uint32_t NextGenLoaderAbiVersion = 4;

// IDs in SCE dynamic metadata are local to one ELF. Only decoded names and
// versions may cross the resolver boundary or survive in a deferred import.
struct LoaderSymbolScope {
    std::string module;
    std::string library;
    std::uint16_t module_version{};
    std::uint16_t library_version{};
    bool operator==(const LoaderSymbolScope&) const = default;
};

struct LoaderNamedIdentity {
    std::uint16_t id{};
    std::uint16_t version{};
    std::string name;
};

enum LoaderProtection : std::uint32_t {
    LoaderRead = 1u << 0,
    LoaderWrite = 1u << 1,
    LoaderExecute = 1u << 2,
};

enum LoaderImportFlag : std::uint32_t {
    LoaderImportFunction = 1u << 0,
    LoaderImportData = 1u << 1,
    LoaderImportTls = 1u << 2,
    LoaderImportWeak = 1u << 3,
    LoaderImportRebind = 1u << 4,
};

enum LoaderBindStatus : int {
    LoaderBindResolved = 0,
    LoaderBindDeferred = 1,
    LoaderBindError = -1,
};

// A TLS symbol is an offset in a provider's per-thread block, never a process VA.
struct LoaderTlsSymbol {
    std::uint64_t module_id{};
    std::uint64_t offset{};
    std::uint64_t static_offset{};
    std::uint64_t memory_size{};
    std::uint64_t symbol_size{};
    bool operator==(const LoaderTlsSymbol&) const = default;
};

struct LoaderHost {
    void* context{};
    int (*register_mapping)(void* context, std::uint64_t address,
                            std::uint64_t byte_count,
                            std::uint32_t protection,
                            const char* label){};
    int (*unregister_mapping)(void* context, std::uint64_t address,
                              std::uint64_t byte_count){};
    int (*bind_import)(void* context, const char* symbol,
                       std::uint32_t flags, std::uint64_t* value,
                       std::uint64_t* symbol_size){};
    // Explicit opt-in until the runtime's HLE provider registry is complete.
    // A scoped miss must never fall back to the name-only callback.
    int (*bind_scoped_import)(void* context, const char* symbol,
                              const LoaderSymbolScope* scope,
                              std::uint32_t flags, std::uint64_t* value,
                              std::uint64_t* symbol_size){};
    int (*bind_tls_import)(void* context, const char* symbol,
                          const LoaderSymbolScope* scope, std::uint32_t flags,
                          LoaderTlsSymbol* value){};
};

struct LoadedRange {
    std::uint64_t address{};
    std::uint64_t byte_count{};
    std::uint32_t protection{};
};

struct LoaderOptions {
    std::uint64_t tls_module_id{1};
    std::uint64_t previous_tls_static_offset{};
    std::uint64_t preferred_image_base{};
    // Optional frontend configuration of a NEW private image only. Called
    // after all segment reads, before relocations, protections or execution.
    // Null preserves the existing loader path byte-for-byte.
    void (*prepare_private_image)(std::span<std::uint8_t>){};
};

struct LoadedSymbol {
    std::string name;
    std::uint64_t address{};
    std::uint64_t size{};
    LoaderSymbolScope scope;
    std::uint32_t kind{};
    LoaderTlsSymbol tls;
};

struct ImportedRelocation {
    std::string name;
    std::uint64_t patch{};
    std::int64_t addend{};
    std::uint64_t symbol_size{};
    std::uint32_t type{};
    std::uint32_t flags{};
    LoaderSymbolScope scope;
};

struct LoadedImage {
    std::uint64_t base{};
    std::uint64_t entry{};
    std::uint64_t mapped_size{};
    std::uint64_t tls_image{};
    std::uint64_t tls_file_size{};
    std::uint64_t tls_memory_size{};
    std::uint64_t tls_alignment{1};
    std::uint64_t tls_alignment_bias{};
    std::uint64_t tls_static_offset{};
    std::uint64_t tls_module_id{};
    std::uint64_t process_param{};
    std::uint64_t eh_frame_header{};
    std::uint64_t eh_frame_header_size{};
    bool next_gen{};
    bool self_container{};
    std::vector<std::uint64_t> preinitializer_functions;
    std::vector<std::uint64_t> initializer_functions;
    std::vector<std::uint64_t> finalizer_functions;
    std::vector<std::string> dependencies;
    std::vector<LoadedSymbol> exported_symbols;
    std::vector<ImportedRelocation> deferred_imports;
    std::vector<LoadedRange> registered_ranges;
    std::vector<LoaderNamedIdentity> import_modules;
    std::vector<LoaderNamedIdentity> import_libraries;
    std::vector<LoaderNamedIdentity> export_modules;
    std::vector<LoaderNamedIdentity> export_libraries;
};

[[nodiscard]] bool LoadNextGenExecutable(
    const char* path, const LoaderHost& host, LoadedImage& image,
    std::string& error, LoaderOptions options = {});
[[nodiscard]] bool RebindNextGenImports(
    const LoaderHost& host, LoadedImage& image, std::string& error);
enum class ImportRebindOutcome {
    Success,
    CleanFailure,
    MappingStateUnsafe,
};
// Unsafe means an OS protection operation may have changed mappings and/or
// relocation slots. Retain all provider images until guest execution drains.
[[nodiscard]] ImportRebindOutcome RebindNextGenImportFamilyDetailed(
    const LoaderHost& host, std::span<LoadedImage* const> images,
    std::string& error);
// Resolve and validate the entire family before changing any relocation slot.
// The caller must keep images/mappings and resolver state stable for this call.
[[nodiscard]] bool RebindNextGenImportFamily(
    const LoaderHost& host, std::span<LoadedImage* const> images,
    std::string& error);
void UnloadNextGenExecutable(
    const LoaderHost& host, LoadedImage& image) noexcept;

}
