#include <jni.h>
#include <algorithm>
#include <array>
#include <cerrno>
#include <cctype>
#include <cstddef>
#include <cstdlib>
#include <fcntl.h>
#include <limits>
#include <mutex>
#include <new>
#include <string>
#include <unordered_set>
#include <unistd.h>
#include <vector>

#include "7z.h"
#include "7zCrc.h"
#include "7zFile.h"

namespace {
struct Budget {
    ISzAlloc api;
    size_t limit;
    size_t used = 0;
};
struct alignas(std::max_align_t) Allocation {
    Budget* owner;
    size_t size;
};
void* Allocate(ISzAllocPtr allocator, size_t size) {
    auto* budget = const_cast<Budget*>(reinterpret_cast<const Budget*>(allocator));
    if (size == 0 || size > budget->limit - budget->used ||
        size > std::numeric_limits<size_t>::max() - sizeof(Allocation)) return nullptr;
    auto* block = static_cast<Allocation*>(std::malloc(sizeof(Allocation) + size));
    if (block == nullptr) return nullptr;
    block->owner = budget;
    block->size = size;
    budget->used += size;
    return block + 1;
}
void Release(ISzAllocPtr, void* pointer) {
    if (pointer == nullptr) return;
    auto* block = static_cast<Allocation*>(pointer) - 1;
    block->owner->used -= block->size;
    std::free(block);
}

class Decoder {
public:
    explicit Decoder(size_t memory) : budget{{Allocate, Release}, memory} {
        File_Construct(&file.file);
        SzArEx_Init(&archive);
    }
    ~Decoder() {
        Release(&budget.api, output);
        SzArEx_Free(&archive, &budget.api);
        File_Close(&file.file);
        if (directory >= 0) close(directory);
    }
    Budget budget;
    CFileInStream file{};
    CSzArEx archive{};
    Byte* output = nullptr;
    size_t outputSize = 0;
    int directory = -1;
};

SRes Extract(const char* source, const char* target, UInt64 maxBytes,
             UInt32 maxFiles, size_t memory) {
    Decoder state(memory);
    if (InFile_Open(&state.file.file, source) != 0) return SZ_ERROR_READ;
    state.directory = open(target, O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    if (state.directory < 0) return SZ_ERROR_WRITE;
    FileInStream_CreateVTable(&state.file);
    CLookToRead2 look{};
    std::array<Byte, 64 * 1024> input{};
    LookToRead2_CreateVTable(&look, False);
    look.realStream = &state.file.vt;
    look.buf = input.data();
    look.bufSize = input.size();
    LookToRead2_INIT(&look)
    static std::once_flag crc;
    std::call_once(crc, CrcGenerateTable);
    SRes result = SzArEx_Open(&state.archive, &look.vt, &state.budget.api, &state.budget.api);
    if (result != SZ_OK) return result;
    if (state.archive.NumFiles == 0 || state.archive.NumFiles > maxFiles) return SZ_ERROR_DATA;
    std::vector<std::string> names;
    std::unordered_set<std::string> unique;
    UInt64 total = 0;
    for (UInt32 index = 0; index < state.archive.NumFiles; ++index) {
        if (SzArEx_IsDir(&state.archive, index)) return SZ_ERROR_DATA;
        const size_t length = SzArEx_GetFileNameUtf16(&state.archive, index, nullptr);
        if (length <= 1 || length > 256) return SZ_ERROR_DATA;
        std::array<UInt16, 256> raw{};
        SzArEx_GetFileNameUtf16(&state.archive, index, raw.data());
        std::string name;
        for (size_t position = 0; position + 1 < length; ++position) {
            UInt16 value = raw[position];
            if (value < 0x20 || value >= 0x7f || value == '/' || value == '\\' || value == ':') {
                return SZ_ERROR_DATA;
            }
            name.push_back(static_cast<char>(value));
        }
        if (name == "." || name == "..") return SZ_ERROR_DATA;
        std::string lower = name;
        std::transform(lower.begin(), lower.end(), lower.begin(),
                       [](unsigned char value) { return std::tolower(value); });
        if (!unique.insert(lower).second) return SZ_ERROR_DATA;
        if (SzBitWithVals_Check(&state.archive.Attribs, index)) {
            UInt32 attributes = state.archive.Attribs.Vals[index];
            if ((attributes & 0x400) != 0 || ((attributes >> 16) & 0170000) == 0120000) {
                return SZ_ERROR_DATA;
            }
        }
        const UInt64 size = SzArEx_GetFileSize(&state.archive, index);
        if (size > maxBytes - total) return SZ_ERROR_MEM;
        total += size;
        names.push_back(std::move(name));
    }
    UInt32 blockIndex = static_cast<UInt32>(-1);
    for (UInt32 index = 0; index < state.archive.NumFiles; ++index) {
        size_t offset = 0, size = 0;
        result = SzArEx_Extract(&state.archive, &look.vt, index, &blockIndex,
                &state.output, &state.outputSize, &offset, &size,
                &state.budget.api, &state.budget.api);
        if (result != SZ_OK) return result;
        if (size != SzArEx_GetFileSize(&state.archive, index) ||
            offset > state.outputSize || size > state.outputSize - offset) return SZ_ERROR_DATA;
        int output = openat(state.directory, names[index].c_str(),
                O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0600);
        if (output < 0) return SZ_ERROR_WRITE;
        size_t written = 0;
        bool okay = true;
        while (written < size) {
            ssize_t count = write(output, state.output + offset + written,
                    std::min<size_t>(size - written, 1024 * 1024));
            if (count < 0 && errno == EINTR) continue;
            if (count <= 0) { okay = false; break; }
            written += static_cast<size_t>(count);
        }
        if (okay && fsync(output) != 0) okay = false;
        if (close(output) != 0) okay = false;
        if (!okay) {
            unlinkat(state.directory, names[index].c_str(), 0);
            return SZ_ERROR_WRITE;
        }
    }
    return SZ_OK;
}
}

extern "C" JNIEXPORT jint JNICALL
Java_app_lsx4_android_RuntimeBridge_extractDriverSevenZipArchive(
    JNIEnv* env, jclass, jstring archive, jstring directory,
    jlong maxBytes, jint maxFiles, jint memoryKiB) {
    if (archive == nullptr || directory == nullptr || maxBytes <= 0 || maxFiles <= 0 ||
        maxFiles > 256 || memoryKiB <= 0 || memoryKiB > 128 * 1024) return SZ_ERROR_PARAM;
    const char* source = env->GetStringUTFChars(archive, nullptr);
    if (source == nullptr) return SZ_ERROR_MEM;
    const char* target = env->GetStringUTFChars(directory, nullptr);
    if (target == nullptr) {
        env->ReleaseStringUTFChars(archive, source);
        return SZ_ERROR_MEM;
    }
    SRes result;
    try {
        result = Extract(source, target, static_cast<UInt64>(maxBytes),
                static_cast<UInt32>(maxFiles), static_cast<size_t>(memoryKiB) * 1024);
    } catch (const std::bad_alloc&) {
        result = SZ_ERROR_MEM;
    }
    env->ReleaseStringUTFChars(directory, target);
    env->ReleaseStringUTFChars(archive, source);
    return result;
}
