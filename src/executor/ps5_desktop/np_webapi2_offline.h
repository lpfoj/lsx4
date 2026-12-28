// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <mutex>
#include <string_view>
#include <unordered_map>

namespace Lsx4::Ps5Desktop {





class NpWebApi2Offline {
public:
    static constexpr std::uint32_t InvalidArgument = 0x80553402;
    static constexpr std::uint32_t RequestNotFound = 0x80553406;
    static constexpr std::uint32_t NotSignedIn = 0x80553407;
    static constexpr std::uint32_t MemoryFault = 0x80020101;

    struct ResponseInformation {
        std::int32_t http_status;
        std::uint32_t padding;
        std::uint64_t error_object;
        std::uint64_t error_object_size;
        std::uint64_t response_data_size;
    };
    static_assert(sizeof(ResponseInformation) == 32);
    static_assert(offsetof(ResponseInformation, error_object) == 8);
    static_assert(offsetof(ResponseInformation, response_data_size) == 24);

    static constexpr bool Handles(std::string_view symbol) {
        return symbol == "+o9816YQhqQ" || symbol == "bEvXpcEk200" ||
               symbol == "sk54bi6FtYM" || symbol == "9X9+cneTGUU" ||
               symbol == "3EI-OSJ65Xc" || symbol == "lQOCF84lvzw" ||
               symbol == "OOY9+ObfKec" || symbol == "zpiPsH7dbFQ" ||
               symbol == "vvzWO-DvG1s" || symbol == "egOOvrnF6mI" ||
               symbol == "HwP3aM+c85c" || symbol == "hksbskNToEA";
    }

    void Reset() {
        const std::lock_guard lock{mutex};
        contexts.clear(); users.clear(); requests.clear();
        next_context = 1; next_user = 1001; next_request = 1000;
    }

    template <class Arguments, class Read, class Write>
    bool Dispatch(std::string_view symbol, const Arguments& a,
                  std::uint64_t& result, Read&& read, Write&& write) {
        if (!Handles(symbol)) return false;
        const std::lock_guard lock{mutex};
        const auto error = [&](std::uint32_t code) {
            result = static_cast<std::uint64_t>(static_cast<std::int64_t>(
                static_cast<std::int32_t>(code)));
            return true;
        };
        const auto success = [&] { result = 0; return true; };
        if (symbol == "+o9816YQhqQ") {
            if (next_context == std::numeric_limits<std::int32_t>::max())
                return error(InvalidArgument);
            const auto id = next_context++;
            contexts.emplace(id, true); result = id; return true;
        }
        if (symbol == "sk54bi6FtYM") {
            const auto context = static_cast<std::int32_t>(a[0]);
            if (!contexts.contains(context) ||
                next_user == std::numeric_limits<std::int32_t>::max())
                return error(InvalidArgument);
            const auto id = next_user++;
            users.emplace(id, context); result = id; return true;
        }
        if (symbol == "bEvXpcEk200" || symbol == "9X9+cneTGUU") {
            const auto id = static_cast<std::int32_t>(a[0]);
            const bool context = symbol == "bEvXpcEk200";
            if (context ? !contexts.contains(id) : !users.contains(id))
                return error(InvalidArgument);
            for (auto it = requests.begin(); it != requests.end();) {
                const auto user = users.find(it->second);
                const bool remove = context
                    ? user != users.end() && user->second == id
                    : it->second == id;
                if (remove) it = requests.erase(it); else ++it;
            }
            if (context) {
                for (auto it = users.begin(); it != users.end();)
                    if (it->second == id) it = users.erase(it); else ++it;
                contexts.erase(id);
            } else users.erase(id);
            return success();
        }
        if (symbol == "3EI-OSJ65Xc") {
            const auto user = static_cast<std::int32_t>(a[0]);
            if (!users.contains(user) || a[5] == 0 ||
                next_request == std::numeric_limits<std::int64_t>::max())
                return error(InvalidArgument);


            const auto id = next_request++;
            requests.emplace(id, user);
            if (!write(a[5], &id, sizeof(id))) {
                requests.erase(id);
                return error(MemoryFault);
            }
            return success();
        }
        const auto id = static_cast<std::int64_t>(a[0]);
        if (!requests.contains(id)) return error(RequestNotFound);
        if (symbol == "vvzWO-DvG1s") {
            requests.erase(id); return success();
        }
        if (symbol == "zpiPsH7dbFQ") return success();
        if (symbol == "egOOvrnF6mI") {
            if (a[1] == 0 || a[2] == 0) return error(InvalidArgument);
            return success();
        }
        if (symbol == "lQOCF84lvzw") {
            if (a[3] != 0) {
                ResponseInformation info{};
                if (!read(a[3], &info, sizeof(info))) return error(MemoryFault);
                info.http_status = 0;
                info.response_data_size = 0;
                if (info.error_object != 0 && info.error_object_size != 0) {
                    const char empty{};
                    if (!write(info.error_object, &empty, 1)) return error(MemoryFault);
                }
                if (!write(a[3], &info, sizeof(info))) return error(MemoryFault);
            }
            return error(NotSignedIn);
        }
        if (symbol == "OOY9+ObfKec") {
            if (a[1] == 0 || a[2] == 0) return error(InvalidArgument);
            return success();
        }
        if (symbol == "HwP3aM+c85c") {
            if (a[1] == 0 || a[2] == 0) return error(InvalidArgument);
            const std::uint64_t length{};
            if (!write(a[2], &length, sizeof(length))) return error(MemoryFault);
            return error(NotSignedIn);
        }
        if (a[1] == 0 || a[2] == 0 || a[3] == 0) return error(InvalidArgument);
        const char empty{};
        if (!write(a[2], &empty, 1)) return error(MemoryFault);
        return error(NotSignedIn);
    }

private:
    std::mutex mutex;
    std::int32_t next_context{1}, next_user{1001};
    std::int64_t next_request{1000};
    std::unordered_map<std::int32_t, bool> contexts;
    std::unordered_map<std::int32_t, std::int32_t> users;
    std::unordered_map<std::int64_t, std::int32_t> requests;
};

}
