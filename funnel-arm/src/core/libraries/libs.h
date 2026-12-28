// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include "core/loader/elf.h"
#include "core/loader/symbols_resolver.h"
#include "core/tls.h"
#ifdef __ANDROID__
#include "core/aerolib/hle_abi_overrides.h"
#define LSX4_REGISTER_TYPED_HLE(nid, address, function)                                             \
    Core::AeroLib::RegisterAndroidX64TypedHleTarget(                                               \
        nid, address, &Core::HostCallWrapperImpl<decltype(&(function)), function>::wrap)
#define LSX4_REGISTER_RAW_HLE(nid, address, function, invoker)                                      \
    Core::AeroLib::RegisterAndroidX64RawHleTarget<                                                  \
        decltype(&Core::HostCallWrapperImpl<decltype(&(function)), function>::wrap), invoker>(      \
        nid, address, &Core::HostCallWrapperImpl<decltype(&(function)), function>::wrap)
#else
#define LSX4_REGISTER_TYPED_HLE(nid, address, function) ((void)0)
#define LSX4_REGISTER_RAW_HLE(nid, address, function, invoker) ((void)0)
#endif

#define LIB_FUNCTION(nid, lib, libversion, mod, function)                                          \
    {                                                                                              \
        Core::Loader::SymbolResolver sr{};                                                         \
        sr.name = nid;                                                                             \
        sr.library = lib;                                                                          \
        sr.library_version = libversion;                                                           \
        sr.module = mod;                                                                           \
        sr.type = Core::Loader::SymbolType::Function;                                              \
        auto func = reinterpret_cast<u64>(HOST_CALL(function));                                    \
        LSX4_REGISTER_TYPED_HLE(nid, func, function);                                               \
        sym->AddSymbol(sr, func);                                                                  \
    }

#define LIB_OBJ(nid, lib, libversion, mod, obj)                                                    \
    {                                                                                              \
        Core::Loader::SymbolResolver sr{};                                                         \
        sr.name = nid;                                                                             \
        sr.library = lib;                                                                          \
        sr.library_version = libversion;                                                           \
        sr.module = mod;                                                                           \
        sr.type = Core::Loader::SymbolType::Object;                                                \
        sym->AddSymbol(sr, reinterpret_cast<u64>(obj));                                            \
    }

#define LIB_FUNCTION_RAW(nid, lib, libversion, mod, function, invoker)                             \
    {                                                                                              \
        Core::Loader::SymbolResolver sr{};                                                         \
        sr.name = nid;                                                                             \
        sr.library = lib;                                                                          \
        sr.library_version = libversion;                                                           \
        sr.module = mod;                                                                           \
        sr.type = Core::Loader::SymbolType::Function;                                              \
        auto func = reinterpret_cast<u64>(HOST_CALL(function));                                    \
        LSX4_REGISTER_RAW_HLE(nid, func, function, invoker);                                       \
        sym->AddSymbol(sr, func);                                                                  \
    }

namespace Libraries {

void InitHLELibs(Core::Loader::SymbolsResolver* sym);

}
