






#include <jni.h>

#include <cstdint>
#include <cstring>
#include <limits>
#include <string>
#include <algorithm>
#include <cctype>
#include <unordered_set>

#include "dll.hpp"

namespace {

class UtfChars {
public:
    UtfChars(JNIEnv* env, jstring value) : env_(env), value_(value) {
        chars_ = value == nullptr ? nullptr : env_->GetStringUTFChars(value, nullptr);
    }

    ~UtfChars() {
        if (chars_ != nullptr) {
            env_->ReleaseStringUTFChars(value_, chars_);
        }
    }

    const char* get() const {
        return chars_;
    }

private:
    JNIEnv* env_;
    jstring value_;
    const char* chars_ = nullptr;
};

bool IsSafeArchivePath(const char* raw_name) {
    if (raw_name == nullptr) {
        return false;
    }
    std::string name(raw_name);
    if (name.empty() || name.size() > 4096 || name.front() == '/' ||
        name.front() == '\\') {
        return false;
    }
    if (name.size() >= 2 &&
        ((name[0] >= 'A' && name[0] <= 'Z') ||
         (name[0] >= 'a' && name[0] <= 'z')) &&
        name[1] == ':') {
        return false;
    }

    size_t begin = 0;
    while (begin <= name.size()) {
        const size_t end = name.find_first_of("/\\", begin);
        const size_t length =
            (end == std::string::npos ? name.size() : end) - begin;
        if (length == 2 && name[begin] == '.' && name[begin + 1] == '.') {
            return false;
        }
        if (end == std::string::npos) {
            break;
        }
        begin = end + 1;
    }
    return true;
}

struct DriverRarBudget {
    std::uint64_t remaining;
};

int CALLBACK UnrarCallback(UINT message, LPARAM user_data, LPARAM, LPARAM size) {
    auto* budget = reinterpret_cast<DriverRarBudget*>(user_data);
    switch (message) {
    case UCM_PROCESSDATA:
        if (budget != nullptr) {
            if (size < 0 || static_cast<std::uint64_t>(size) > budget->remaining) {
                return -1;
            }
            budget->remaining -= static_cast<std::uint64_t>(size);
        }
        return 1;
    case UCM_LARGEDICT:
        return budget == nullptr ? 1 : -1;
    default:
        return -1;
    }
}

}

static jint ExtractRarArchive(
    JNIEnv* env, jclass, jstring archive_path, jstring destination_path,
    jlong maximum_bytes, jint maximum_files, jint dictionary_limit_kib) {
    UtfChars archive_chars(env, archive_path);
    UtfChars destination_chars(env, destination_path);
    if (archive_chars.get() == nullptr || destination_chars.get() == nullptr ||
        maximum_bytes <= 0 || maximum_files <= 0) {
        return ERAR_BAD_DATA;
    }

    RAROpenArchiveDataEx open_data{};
    DriverRarBudget budget{static_cast<std::uint64_t>(maximum_bytes)};
    if (dictionary_limit_kib > 0) {
        open_data.Callback = UnrarCallback;
        open_data.UserData = reinterpret_cast<LPARAM>(&budget);
    }
    open_data.ArcName = const_cast<char*>(archive_chars.get());
    open_data.OpenMode = RAR_OM_EXTRACT;
    HANDLE archive = RAROpenArchiveEx(&open_data);
    if (archive == nullptr) {
        return open_data.OpenResult == 0 ? ERAR_BAD_ARCHIVE :
                                           static_cast<jint>(open_data.OpenResult);
    }
    RARSetCallback(archive, UnrarCallback,
                   dictionary_limit_kib > 0 ? reinterpret_cast<LPARAM>(&budget) : 0);

    std::uint64_t total_bytes = 0;
    int files = 0;
    int result = ERAR_SUCCESS;
    std::unordered_set<std::string> driver_names;
    for (;;) {
        RARHeaderDataEx header{};
        result = RARReadHeaderEx(archive, &header);
        if (result == ERAR_END_ARCHIVE) {
            result = ERAR_SUCCESS;
            break;
        }
        if (result != ERAR_SUCCESS) {
            break;
        }
        if (!IsSafeArchivePath(header.FileName) || header.RedirType != 0) {
            result = ERAR_BAD_DATA;
            break;
        }
        if (dictionary_limit_kib > 0) {
            std::string name(header.FileName);
            std::transform(name.begin(), name.end(), name.begin(),
                           [](unsigned char c) { return std::tolower(c); });
            if ((header.Flags & RHDF_DIRECTORY) != 0 || name.find_first_of("/\\:") != std::string::npos ||
                name == "." || name == ".." || !driver_names.insert(name).second ||
                header.DictSize > static_cast<unsigned int>(dictionary_limit_kib)) {
                result = ERAR_BAD_DATA;
                break;
            }
        }
        if ((header.Flags & RHDF_DIRECTORY) == 0) {
            if (++files > maximum_files) {
                result = ERAR_BAD_DATA;
                break;
            }
            const std::uint64_t size =
                static_cast<std::uint64_t>(header.UnpSize) |
                (static_cast<std::uint64_t>(header.UnpSizeHigh) << 32U);
            const std::uint64_t limit = static_cast<std::uint64_t>(maximum_bytes);
            if (size > limit || total_bytes > limit - size) {
                result = ERAR_EWRITE;
                break;
            }
            total_bytes += size;
        }

        result = RARProcessFile(
            archive, RAR_EXTRACT, const_cast<char*>(destination_chars.get()), nullptr);
        if (result != ERAR_SUCCESS) {
            break;
        }
    }

    const int close_result = RARCloseArchive(archive);
    if (result == ERAR_SUCCESS && close_result != ERAR_SUCCESS) {
        result = close_result;
    }
    return result;
}

extern "C" JNIEXPORT jint JNICALL
Java_app_lsx4_android_RuntimeBridge_extractRarArchive(
    JNIEnv* env, jclass type, jstring archive_path, jstring destination_path,
    jlong maximum_bytes, jint maximum_files) {
    return ExtractRarArchive(env, type, archive_path, destination_path,
                            maximum_bytes, maximum_files, 0);
}

extern "C" JNIEXPORT jint JNICALL
Java_app_lsx4_android_RuntimeBridge_extractDriverRarArchive(
    JNIEnv* env, jclass type, jstring archive_path, jstring destination_path,
    jlong maximum_bytes, jint maximum_files, jint dictionary_limit_kib) {
    if (dictionary_limit_kib <= 0 || dictionary_limit_kib > 128 * 1024) {
        return ERAR_BAD_DATA;
    }
    return ExtractRarArchive(env, type, archive_path, destination_path,
                            maximum_bytes, maximum_files, dictionary_limit_kib);
}
