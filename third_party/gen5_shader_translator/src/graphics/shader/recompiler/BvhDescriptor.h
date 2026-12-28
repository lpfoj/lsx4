#ifndef LSX4_GEN5_BVH_DESCRIPTOR_H
#define LSX4_GEN5_BVH_DESCRIPTOR_H

#include <array>
#include <cstdint>

namespace Libs::Graphics::ShaderRecompiler {
// BVH descriptors are not ordinary buffer/texture descriptors. The leased
// SSBO backend deliberately rejects trees outside its existing 256 MiB cap.
struct BvhDescriptorRange {
    uint64_t address = 0;
    uint64_t bytes = 0;
    uint32_t last_block = 0;
};
inline bool DecodeBoundedBvhDescriptor(const std::array<uint32_t, 8>& words,
                                       uint32_t count, BvhDescriptorRange& output) {
    if (count != 4 || (words[3] >> 28) != 8) return false;
    const uint64_t address = (uint64_t(words[0]) | (uint64_t(words[1] & 0xff) << 32)) << 8;
    const uint64_t last = uint64_t(words[2]) | (uint64_t(words[3] & 0x3ff) << 32);
    constexpr uint64_t max_bytes = 0x10000000;
    if (last >= max_bytes / 64 || address == 0) return false;
    const uint64_t bytes = (last + 1) * 64;
    if (address >= (uint64_t(1) << 48) || bytes > (uint64_t(1) << 48) - address)
        return false;
    output = {address, bytes, uint32_t(last)};
    return true;
}
} // namespace Libs::Graphics::ShaderRecompiler
#endif
