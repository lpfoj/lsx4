// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include "common/assert.h"
#include "core/libraries/kernel/process.h"
#include "core/libraries/videoout/buffer.h"
#include "shader_recompiler/resource.h"
#include "video_core/renderer_vulkan/liverpool_to_vk.h"
#include "video_core/texture_cache/host_compatibility.h"
#include "video_core/texture_cache/image_info.h"
#include "video_core/texture_cache/tile.h"

#include <magic_enum/magic_enum.hpp>

#ifdef __ANDROID__
#include <android/log.h>
#endif

namespace VideoCore {

using namespace Vulkan;
using Libraries::VideoOut::TilingMode;
using VideoOutFormat = Libraries::VideoOut::PixelFormat;

static vk::Format ConvertPixelFormat(const VideoOutFormat format) {
    switch (format) {
    case VideoOutFormat::A8B8G8R8Srgb:
    case VideoOutFormat::A8R8G8B8Srgb:
        return vk::Format::eR8G8B8A8Srgb;
    case VideoOutFormat::A2R10G10B10:
    case VideoOutFormat::A2R10G10B10Srgb:
    case VideoOutFormat::A2R10G10B10Bt2020Pq:
        return vk::Format::eA2B10G10R10UnormPack32;
    default:
        break;
    }
    UNREACHABLE_MSG("Unknown format={}", static_cast<u32>(format));
    return {};
}

ImageInfo::ImageInfo(const Libraries::VideoOut::BufferAttributeGroup& group,
                     VAddr cpu_address) noexcept {
    const auto& attrib = group.attrib;
    props.is_tiled = attrib.tiling_mode == TilingMode::Tile;
    tile_mode =
        props.is_tiled ? AmdGpu::TileMode::Display2DThin : AmdGpu::TileMode::DisplayLinearAligned;
    array_mode = AmdGpu::GetArrayMode(tile_mode);
    pixel_format = ConvertPixelFormat(attrib.pixel_format);
    type = AmdGpu::ImageType::Color2D;
    size.width = attrib.width;
    size.height = attrib.height;
    pitch = attrib.tiling_mode == TilingMode::Linear ? size.width : (size.width + 127) & (~127);
    num_bits = attrib.pixel_format != VideoOutFormat::A16R16G16B16Float ? 32 : 64;
    ASSERT(num_bits == 32);

    guest_address = cpu_address;
    UpdateSize();
}

ImageInfo::ImageInfo(const AmdGpu::ColorBuffer& buffer, AmdGpu::CbDbExtent hint) noexcept {
    props.is_tiled = buffer.IsTiled();
    tile_mode = buffer.GetTileMode();
    array_mode = AmdGpu::GetArrayMode(tile_mode);
    pixel_format = LiverpoolToVK::SurfaceFormat(buffer.GetDataFmt(), buffer.GetNumberFmt());
    num_samples = buffer.NumSamples();
    num_bits = NumBitsPerBlock(buffer.GetDataFmt());
    type = AmdGpu::ImageType::Color2D;
    size.width = hint.Valid() ? hint.width : buffer.Pitch();
    size.height = hint.Valid() ? hint.height : buffer.Height();
    size.depth = 1;
    pitch = buffer.Pitch();
    resources.layers = buffer.NumSlices();
    meta_info.cmask_addr = buffer.info.fast_clear ? buffer.CmaskAddress() : 0;
    meta_info.fmask_addr = buffer.info.compression ? buffer.FmaskAddress() : 0;

    guest_address = buffer.Address();
    if (props.is_tiled) {
        guest_size = buffer.GetColorSliceSize() * resources.layers;
        mips_layout[0] = MipInfo(guest_size, pitch, buffer.Height(), 0);
    } else {
        std::tie(std::ignore, std::ignore, guest_size) =
            ImageSizeLinearAligned(pitch, size.height, num_bits, num_samples);
        guest_size *= resources.layers;
        mips_layout[0] = MipInfo(guest_size, pitch, size.height, 0);
    }
    alt_tile = Libraries::Kernel::sceKernelIsNeoMode() && buffer.info.alt_tile_mode;
}

ImageInfo::ImageInfo(const AmdGpu::DepthBuffer& buffer, u32 num_slices, VAddr htile_address,
                     AmdGpu::CbDbExtent hint, bool write_buffer) noexcept {
    tile_mode = buffer.GetTileMode();
    array_mode = AmdGpu::GetArrayMode(tile_mode);
    pixel_format = LiverpoolToVK::DepthFormat(buffer.z_info.format, buffer.stencil_info.format);
    type = AmdGpu::ImageType::Color2D;
    props.is_tiled = buffer.IsTiled();
    props.is_depth = true;
    props.has_stencil = buffer.stencil_info.format != AmdGpu::DepthBuffer::StencilFormat::Invalid;
    num_samples = buffer.NumSamples();
    num_bits = buffer.NumBits();
    size.width = hint.Valid() ? hint.width : buffer.Pitch();
    size.height = hint.Valid() ? hint.height : buffer.Height();
    size.depth = 1;
    pitch = buffer.Pitch();
    resources.layers = num_slices;
    meta_info.htile_addr = buffer.z_info.tile_surface_enable ? htile_address : 0;

    stencil_addr = write_buffer ? buffer.StencilWriteAddress() : buffer.StencilAddress();

    guest_address = write_buffer ? buffer.DepthWriteAddress() : buffer.DepthAddress();
    if (props.is_tiled) {
        guest_size = buffer.GetDepthSliceSize() * resources.layers;
        mips_layout[0] = MipInfo(guest_size, pitch, buffer.Height(), 0);
    } else {
        std::tie(std::ignore, std::ignore, guest_size) =
            ImageSizeLinearAligned(pitch, size.height, num_bits, num_samples);
        guest_size *= resources.layers;
        mips_layout[0] = MipInfo(guest_size, pitch, size.height, 0);
    }
    // The stencil plane has one byte per sample, with depth's tiling and layers.
    // pitch * height alone loses array layers, samples and tiled padding.
    stencil_size = guest_size / (num_bits >> 3);
}

ImageInfo::ImageInfo(const AmdGpu::Image& image, const Shader::ImageResource& desc) noexcept {
    tile_mode = image.GetTileMode();
    array_mode = AmdGpu::GetArrayMode(tile_mode);
    pixel_format = LiverpoolToVK::SurfaceFormat(image.GetDataFmt(), image.GetNumberFmt());
    if (desc.is_depth) {
        pixel_format = LiverpoolToVK::PromoteFormatToDepth(pixel_format);
        props.is_depth = true;
    }
    type = image.GetBaseType();
    props.is_tiled = image.IsTiled();
    props.is_volume = type == AmdGpu::ImageType::Color3D;
    props.is_pow2 = image.pow2pad;
    props.is_block = AmdGpu::IsBlockCoded(image.GetDataFmt());
    size.width = image.width + 1;
    size.height = image.height + 1;
    size.depth = props.is_volume ? image.depth + 1 : 1;
    pitch = image.Pitch();
    resources.levels = image.NumLevels();
    resources.layers = image.NumLayers();
    num_samples = image.NumSamples();
    num_bits = NumBitsPerBlock(image.GetDataFmt());
    bank_swizzle = image.GetBankSwizzle();

    guest_address = image.Address();

    alt_tile = Libraries::Kernel::sceKernelIsNeoMode() && image.alt_tile_mode;
    UpdateSize();
}

bool ImageInfo::IsCompatible(const ImageInfo& info) const {
    return (IsVulkanFormatCompatible(pixel_format, info.pixel_format) ||
            IsVulkanFormatCompatible(info.pixel_format, pixel_format)) &&
           num_samples == info.num_samples && num_bits == info.num_bits;
}

void ImageInfo::UpdateSize() {
    guest_size = 0;
    micro_tiled_mips = 0;
    for (s32 mip = 0; mip < resources.levels; ++mip) {
        u32 mip_w = pitch >> mip;
        u32 mip_h = size.height >> mip;
        if (props.is_block) {
            mip_w = (mip_w + 3) / 4;
            mip_h = (mip_h + 3) / 4;
        }
        mip_w = std::max(mip_w, 1u);
        mip_h = std::max(mip_h, 1u);
        u32 mip_d = std::max(size.depth >> mip, 1u);
        u32 thickness = 1;

        // CI macro mip tails are power-of-two padded before selecting their layout.
        const bool macro_mip = mip > 0 &&
                               (array_mode == AmdGpu::ArrayMode::Array2DTiledThin1 ||
                                array_mode == AmdGpu::ArrayMode::Array2DTiledThick ||
                                array_mode == AmdGpu::ArrayMode::Array3DTiledThin1);
        if (props.is_pow2 || macro_mip) {
            mip_w = std::bit_ceil(mip_w);
            mip_h = std::bit_ceil(mip_h);
            mip_d = std::bit_ceil(mip_d);
        }

        auto& mip_info = mips_layout[mip];
        switch (array_mode) {
        case AmdGpu::ArrayMode::ArrayLinearAligned: {
            std::tie(mip_info.pitch, mip_info.height, mip_info.size) =
                ImageSizeLinearAligned(mip_w, mip_h, num_bits, num_samples);
            break;
        }
        case AmdGpu::ArrayMode::Array1DTiledThick:
            thickness = 4;
            mip_d += (-mip_d) & (thickness - 1);
            [[fallthrough]];
        case AmdGpu::ArrayMode::Array1DTiledThin1: {
            std::tie(mip_info.pitch, mip_info.height, mip_info.size) =
                ImageSizeMicroTiled(mip_w, mip_h, thickness, num_bits, num_samples);
            break;
        }
        case AmdGpu::ArrayMode::Array2DTiledThick:
            thickness = 4;
            mip_d += (-mip_d) & (thickness - 1);
            [[fallthrough]];
        case AmdGpu::ArrayMode::Array2DTiledThin1:
        case AmdGpu::ArrayMode::Array3DTiledThin1: {
            ASSERT(!props.is_block);
            bool micro_tiled = false;
            std::tie(mip_info.pitch, mip_info.height, mip_info.size) = ImageSizeMacroTiled(
                mip_w, mip_h, thickness, num_bits, num_samples, tile_mode, mip, alt_tile, &micro_tiled);
            if (micro_tiled) {
                micro_tiled_mips |= 1u << mip;
            }
            break;
        }
        default: {
#ifdef __ANDROID__
            // This fatal path must remain visible when the regular gameplay log is disabled.
            __android_log_print(
                ANDROID_LOG_ERROR, "LSX4Native",
                "[EXECUTOR_IMAGE_LAYOUT_REJECT] arrayMode=%u tileMode=%u type=%llu "
                "width=%u height=%u depth=%u pitch=%u levels=%u layers=%u mip=%d "
                "bpp=%u samples=%u addr=0x%llx block=%u tiled=%u volume=%u pow2=%u alt=%u",
                static_cast<unsigned>(array_mode), static_cast<unsigned>(tile_mode),
                static_cast<unsigned long long>(type), size.width, size.height, size.depth, pitch,
                resources.levels, resources.layers, static_cast<int>(mip), num_bits, num_samples,
                static_cast<unsigned long long>(guest_address), static_cast<unsigned>(props.is_block),
                static_cast<unsigned>(props.is_tiled), static_cast<unsigned>(props.is_volume),
                static_cast<unsigned>(props.is_pow2), static_cast<unsigned>(alt_tile));
#endif
            UNREACHABLE_MSG("Unknown array mode {}", magic_enum::enum_name(array_mode));
        }
        }
        if (props.is_block) {
            mip_info.pitch = std::max(mip_info.pitch * 4, 32u);
            // Convert the actual block-row footprint to texels. Micro tiling
            // already pads to8 rows; linear layouts may have fewer. Inventing
            // 32texel rows here changes Vulkan's array/depth stride without
            // allocating those bytes, so copies read beyond the second slice.
            mip_info.height *= 4;
        }
        mip_info.size *= mip_d * resources.layers;
        mip_info.offset = guest_size;
        guest_size += mip_info.size;
    }
}

s32 ImageInfo::MipOf(const ImageInfo& info) const {
    if (!IsCompatible(info)) {
        return -1;
    }

    if (info.array_mode != array_mode) {
        return -1;
    }

    if (resources.levels != 1) {
        return -1;
    }

    auto mip = -1;
    for (auto m = 0; m < info.resources.levels; ++m) {
        const auto& [mip_size, mip_pitch, mip_height, mip_ofs] = info.mips_layout[m];
        const VAddr mip_base = info.guest_address + mip_ofs;
        const VAddr mip_end = mip_base + mip_size;
        const u32 slice_size = mip_size / info.resources.layers;
        if (guest_address >= mip_base && guest_address < mip_end &&
            (guest_address - mip_base) % slice_size == 0) {
            mip = m;
            break;
        }
    }

    if (mip < 0) {
        return -1;
    }

    const auto curr_block_dim = BlockDim();
    const auto info_block_dim = info.BlockDim();

    const auto mip_w = std::max(info_block_dim.width >> mip, 1u);
    const auto mip_h = std::max(info_block_dim.height >> mip, 1u);
    if ((curr_block_dim.width != mip_w) || (curr_block_dim.height != mip_h)) {
        return -1;
    }

    const auto mip_d = std::max(info.size.depth >> mip, 1u);
    if (info.type == AmdGpu::ImageType::Color3D && type == AmdGpu::ImageType::Color2D) {
        if (resources.layers != mip_d) {
            return -1;
        }
    } else {
        if (type != info.type) {
            return -1;
        }
    }

    return mip;
}

s32 ImageInfo::SliceOf(const ImageInfo& info, s32 mip) const {
    if (mip < 0 || static_cast<u32>(mip) >= info.resources.levels ||
        info.resources.layers == 0 || guest_size == 0 || !IsCompatible(info)) {
        return -1;
    }

    if (type != info.type) {
        return -1;
    }

    const auto curr_block_dim = BlockDim();
    const auto info_block_dim = info.BlockDim();

    const auto mip_w = std::max(info_block_dim.width >> mip, 1u);
    const auto mip_h = std::max(info_block_dim.height >> mip, 1u);
    if ((curr_block_dim.width != mip_w) || (curr_block_dim.height != mip_h)) {
        return -1;
    }

    const auto& mip_info = info.mips_layout[mip];
    if (mip_info.size == 0 || mip_info.size % info.resources.layers != 0) {
        return -1;
    }
    const u32 slice_size = mip_info.size / info.resources.layers;
    if (guest_size % slice_size != 0 || guest_address < info.guest_address) {
        return -1;
    }
    const u64 allocation_offset = guest_address - info.guest_address;
    if (allocation_offset < mip_info.offset) {
        return -1;
    }
    const u64 mip_offset = allocation_offset - mip_info.offset;
    if (mip_offset >= mip_info.size || guest_size > mip_info.size - mip_offset ||
        mip_offset % slice_size != 0) {
        return -1;
    }

    // Return an array layer, independent of how many layers this view covers.
    return static_cast<s32>(mip_offset / slice_size);
}

}
