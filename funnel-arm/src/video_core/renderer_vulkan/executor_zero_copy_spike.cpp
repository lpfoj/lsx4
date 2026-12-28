// SPDX-License-Identifier: GPL-2.0-or-later
// Zero-copy feasibility spike (Android only, marker run-diag-zero-copy-spike).
//
// The GPU thread spends most of its time copying and tracking guest memory
// that the GPU could read directly. This one-shot probe, executed once the
// Vulkan device exists, measures what the platform allows:
//   1. KGSL user-address import (IOCTL_KGSL_GPUOBJ_IMPORT, KGSL_USER_MEM_TYPE_ADDR)
//      of an anonymous mapping and of a memfd mapping, with and without the
//      IO-coherent flag; the echoed memdesc flags say whether the GPU mapping
//      is coherent, the info size says how much of the VMA got pinned.
//   2. dma_heap/system allocation, CPU mapping, Vulkan import through
//      VK_KHR_external_memory_fd + VK_EXT_external_memory_dma_buf, a GPU copy
//      to a host-visible buffer (content check), a second copy after a CPU
//      write without any cache maintenance (coherency check) and the copy
//      bandwidth from imported memory versus device-local memory.
// Every step logs a [EXECUTOR_ZERO_COPY_SPIKE] line; nothing here touches the
// emulator state.

#include "video_core/renderer_vulkan/executor_zero_copy_spike.h"

#ifdef __ANDROID__

#include <chrono>
#include <cstring>
#include <fcntl.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <unistd.h>
#include <linux/dma-heap.h>
#include <android/log.h>

namespace Vulkan {
namespace {

#define ZC_LOG(...) __android_log_print(ANDROID_LOG_INFO, "LSX4Native", "[EXECUTOR_ZERO_COPY_SPIKE] " __VA_ARGS__)

// Subset of msm_kgsl.h (kernel UAPI), copied verbatim.
constexpr int KgslIocType = 0x09;
constexpr u64 KgslMemflagsIoCoherent = 1ULL << 31;
constexpr u64 KgslCachemodeShift = 26;
constexpr u64 KgslCachemodeWriteback = 3;
constexpr unsigned KgslUserMemTypeAddr = 0x2;
struct KgslGpuobjImport {
    u64 priv;
    u64 priv_len;
    u64 flags;
    unsigned int type;
    unsigned int id;
};
struct KgslGpuobjImportUseraddr {
    u64 virtaddr;
};
struct KgslGpuobjInfo {
    u64 gpuaddr;
    u64 flags;
    u64 size;
    u64 va_len;
    u64 va_addr;
    unsigned int id;
};
struct KgslGpuobjFree {
    u64 flags;
    u64 priv;
    unsigned int id;
    unsigned int type;
    unsigned int len;
};
#define IOCTL_KGSL_GPUOBJ_FREE _IOW(KgslIocType, 0x46, KgslGpuobjFree)
#define IOCTL_KGSL_GPUOBJ_INFO _IOWR(KgslIocType, 0x47, KgslGpuobjInfo)
#define IOCTL_KGSL_GPUOBJ_IMPORT _IOWR(KgslIocType, 0x48, KgslGpuobjImport)

constexpr size_t SpikeBytes = 4u << 20;
constexpr size_t BandwidthBytes = 64u << 20;

void KgslImportProbe(int kgsl_fd, const char* label, void* base, u64 flags) {
    KgslGpuobjImportUseraddr useraddr{.virtaddr = reinterpret_cast<u64>(base)};
    KgslGpuobjImport req{
        .priv = reinterpret_cast<u64>(&useraddr),
        .priv_len = sizeof(useraddr),
        .flags = flags,
        .type = KgslUserMemTypeAddr,
        .id = 0,
    };
    const int ret = ioctl(kgsl_fd, IOCTL_KGSL_GPUOBJ_IMPORT, &req);
    if (ret != 0) {
        ZC_LOG("kgsl-import %s flags=0x%llx FAILED errno=%d (%s)", label,
               static_cast<unsigned long long>(flags), errno, strerror(errno));
        return;
    }
    KgslGpuobjInfo info{.id = req.id};
    const int info_ret = ioctl(kgsl_fd, IOCTL_KGSL_GPUOBJ_INFO, &info);
    ZC_LOG("kgsl-import %s flags=0x%llx OK id=%u echoedFlags=0x%llx info=%d gpuaddr=0x%llx size=%llu "
           "memdescFlags=0x%llx iocoherent=%d",
           label, static_cast<unsigned long long>(flags), req.id,
           static_cast<unsigned long long>(req.flags), info_ret,
           static_cast<unsigned long long>(info.gpuaddr), static_cast<unsigned long long>(info.size),
           static_cast<unsigned long long>(info.flags),
           (info.flags & KgslMemflagsIoCoherent) != 0 ? 1 : 0);
    KgslGpuobjFree free_req{.flags = 0, .priv = 0, .id = req.id, .type = 0, .len = 0};
    ioctl(kgsl_fd, IOCTL_KGSL_GPUOBJ_FREE, &free_req);
}

void KgslStage() {
    const int kgsl_fd = open("/dev/kgsl-3d0", O_RDWR | O_CLOEXEC);
    if (kgsl_fd < 0) {
        ZC_LOG("kgsl open FAILED errno=%d (%s)", errno, strerror(errno));
        return;
    }
    ZC_LOG("kgsl open OK");
    const u64 coherent_flags =
        KgslMemflagsIoCoherent | (KgslCachemodeWriteback << KgslCachemodeShift);

    // Anonymous mapping with guard pages on both sides so the VMA cannot merge.
    void* anon = mmap(nullptr, SpikeBytes + 2 * 4096, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (anon != MAP_FAILED) {
        u8* body = static_cast<u8*>(anon) + 4096;
        mprotect(body, SpikeBytes, PROT_READ | PROT_WRITE);
        std::memset(body, 0x5a, SpikeBytes);
        KgslImportProbe(kgsl_fd, "anon", body, 0);
        KgslImportProbe(kgsl_fd, "anon", body, coherent_flags);
        munmap(anon, SpikeBytes + 2 * 4096);
    }

    // memfd mapping (the guest backing is a memfd): a dedicated VMA of exactly
    // SpikeBytes at a file offset, again fenced by guard pages.
    const int memfd = static_cast<int>(syscall(__NR_memfd_create, "zc-spike", 0));
    if (memfd >= 0 && ftruncate(memfd, 4 * SpikeBytes) == 0) {
        void* reserve = mmap(nullptr, SpikeBytes + 2 * 4096, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        if (reserve != MAP_FAILED) {
            u8* body = static_cast<u8*>(reserve) + 4096;
            void* mapped = mmap(body, SpikeBytes, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_FIXED, memfd,
                                static_cast<off_t>(SpikeBytes));
            if (mapped != MAP_FAILED) {
                std::memset(body, 0xa5, SpikeBytes);
                KgslImportProbe(kgsl_fd, "memfd", body, 0);
                KgslImportProbe(kgsl_fd, "memfd", body, coherent_flags);
            } else {
                ZC_LOG("memfd map FAILED errno=%d", errno);
            }
            munmap(reserve, SpikeBytes + 2 * 4096);
        }
    } else {
        ZC_LOG("memfd create/truncate FAILED errno=%d", errno);
    }
    if (memfd >= 0) {
        close(memfd);
    }
    close(kgsl_fd);
}

struct HostBuffer {
    vk::Buffer buffer{};
    vk::DeviceMemory memory{};
    void* mapped{nullptr};
};

bool CreateBuffer(vk::Device device, vk::PhysicalDevice physical_device, vk::DeviceSize size,
                  vk::BufferUsageFlags usage, vk::MemoryPropertyFlags wanted, bool external,
                  HostBuffer& out, const char* label) {
    vk::ExternalMemoryBufferCreateInfo external_info{
        .handleTypes = vk::ExternalMemoryHandleTypeFlagBits::eDmaBufEXT,
    };
    vk::BufferCreateInfo buffer_ci{
        .pNext = external ? &external_info : nullptr,
        .size = size,
        .usage = usage,
        .sharingMode = vk::SharingMode::eExclusive,
    };
    auto [buffer_result, buffer] = device.createBuffer(buffer_ci);
    if (buffer_result != vk::Result::eSuccess) {
        ZC_LOG("%s createBuffer FAILED %s", label, vk::to_string(buffer_result).c_str());
        return false;
    }
    out.buffer = buffer;
    const auto requirements = device.getBufferMemoryRequirements(buffer);
    const auto memory_properties = physical_device.getMemoryProperties();
    u32 type_index = UINT32_MAX;
    for (u32 i = 0; i < memory_properties.memoryTypeCount; ++i) {
        if ((requirements.memoryTypeBits & (1u << i)) == 0) {
            continue;
        }
        if ((memory_properties.memoryTypes[i].propertyFlags & wanted) == wanted) {
            type_index = i;
            break;
        }
    }
    if (type_index == UINT32_MAX) {
        ZC_LOG("%s no memory type for wanted=0x%x", label, static_cast<u32>(wanted));
        return false;
    }
    vk::MemoryAllocateInfo alloc_info{
        .allocationSize = requirements.size,
        .memoryTypeIndex = type_index,
    };
    auto [memory_result, memory] = device.allocateMemory(alloc_info);
    if (memory_result != vk::Result::eSuccess) {
        ZC_LOG("%s allocateMemory FAILED %s", label, vk::to_string(memory_result).c_str());
        return false;
    }
    out.memory = memory;
    if (device.bindBufferMemory(buffer, memory, 0) != vk::Result::eSuccess) {
        ZC_LOG("%s bindBufferMemory FAILED", label);
        return false;
    }
    if (wanted & vk::MemoryPropertyFlagBits::eHostVisible) {
        auto [map_result, mapped] = device.mapMemory(memory, 0, size);
        if (map_result != vk::Result::eSuccess) {
            ZC_LOG("%s mapMemory FAILED", label);
            return false;
        }
        out.mapped = mapped;
    }
    ZC_LOG("%s created size=%llu typeIndex=%u flags=0x%x", label,
           static_cast<unsigned long long>(size), type_index,
           static_cast<u32>(memory_properties.memoryTypes[type_index].propertyFlags));
    return true;
}

void DestroyBuffer(vk::Device device, HostBuffer& buffer) {
    if (buffer.mapped) {
        device.unmapMemory(buffer.memory);
    }
    if (buffer.buffer) {
        device.destroyBuffer(buffer.buffer);
    }
    if (buffer.memory) {
        device.freeMemory(buffer.memory);
    }
    buffer = {};
}

// Submits one buffer copy and waits for it; returns the GPU-side wall time in microseconds.
double CopyAndWait(vk::Device device, vk::Queue queue, vk::CommandPool pool, vk::Fence fence,
                   vk::Buffer src, vk::Buffer dst, vk::DeviceSize size) {
    vk::CommandBufferAllocateInfo cb_info{
        .commandPool = pool,
        .level = vk::CommandBufferLevel::ePrimary,
        .commandBufferCount = 1,
    };
    auto [cb_result, cbs] = device.allocateCommandBuffers(cb_info);
    if (cb_result != vk::Result::eSuccess) {
        return -1.0;
    }
    vk::CommandBuffer cb = cbs.front();
    vk::CommandBufferBeginInfo begin{.flags = vk::CommandBufferUsageFlagBits::eOneTimeSubmit};
    (void)cb.begin(begin);
    vk::BufferCopy region{.srcOffset = 0, .dstOffset = 0, .size = size};
    cb.copyBuffer(src, dst, region);
    (void)cb.end();
    vk::SubmitInfo submit{.commandBufferCount = 1, .pCommandBuffers = &cb};
    (void)device.resetFences(fence);
    const auto t0 = std::chrono::steady_clock::now();
    if (queue.submit(submit, fence) != vk::Result::eSuccess) {
        device.freeCommandBuffers(pool, cb);
        return -1.0;
    }
    (void)device.waitForFences(fence, VK_TRUE, UINT64_MAX);
    const auto t1 = std::chrono::steady_clock::now();
    device.freeCommandBuffers(pool, cb);
    return std::chrono::duration<double, std::micro>(t1 - t0).count();
}

void DmaBufStage(vk::PhysicalDevice physical_device, vk::Device device, vk::Queue queue,
                 u32 queue_family, bool has_fd_ext, bool has_dmabuf_ext) {
    const int heap_fd = open("/dev/dma_heap/system", O_RDONLY | O_CLOEXEC);
    if (heap_fd < 0) {
        ZC_LOG("dma_heap open FAILED errno=%d (%s)", errno, strerror(errno));
        return;
    }
    dma_heap_allocation_data alloc{
        .len = BandwidthBytes,
        .fd = 0,
        .fd_flags = O_RDWR | O_CLOEXEC,
        .heap_flags = 0,
    };
    if (ioctl(heap_fd, DMA_HEAP_IOCTL_ALLOC, &alloc) != 0) {
        ZC_LOG("dma_heap alloc FAILED errno=%d (%s)", errno, strerror(errno));
        close(heap_fd);
        return;
    }
    close(heap_fd);
    const int buf_fd = static_cast<int>(alloc.fd);
    ZC_LOG("dma_heap alloc OK fd=%d bytes=%llu", buf_fd, static_cast<unsigned long long>(BandwidthBytes));
    u8* cpu = static_cast<u8*>(mmap(nullptr, BandwidthBytes, PROT_READ | PROT_WRITE, MAP_SHARED, buf_fd, 0));
    if (cpu == MAP_FAILED) {
        ZC_LOG("dma_buf mmap FAILED errno=%d", errno);
        close(buf_fd);
        return;
    }
    for (size_t i = 0; i < BandwidthBytes; i += 4096) {
        cpu[i] = static_cast<u8>(i >> 12);
        cpu[i + 1] = 0x11;
    }
    if (!has_fd_ext || !has_dmabuf_ext) {
        ZC_LOG("vulkan import skipped: fdExt=%d dmabufExt=%d", has_fd_ext ? 1 : 0, has_dmabuf_ext ? 1 : 0);
        munmap(cpu, BandwidthBytes);
        close(buf_fd);
        return;
    }
    // Vulkan import (the driver dups the fd).
    auto [props_result, fd_props] =
        device.getMemoryFdPropertiesKHR(vk::ExternalMemoryHandleTypeFlagBits::eDmaBufEXT, buf_fd);
    ZC_LOG("getMemoryFdPropertiesKHR %s memoryTypeBits=0x%x", vk::to_string(props_result).c_str(),
           props_result == vk::Result::eSuccess ? fd_props.memoryTypeBits : 0u);
    vk::ExternalMemoryBufferCreateInfo external_info{
        .handleTypes = vk::ExternalMemoryHandleTypeFlagBits::eDmaBufEXT,
    };
    vk::BufferCreateInfo import_buffer_ci{
        .pNext = &external_info,
        .size = BandwidthBytes,
        .usage = vk::BufferUsageFlagBits::eTransferSrc | vk::BufferUsageFlagBits::eTransferDst |
                 vk::BufferUsageFlagBits::eStorageBuffer,
        .sharingMode = vk::SharingMode::eExclusive,
    };
    auto [ib_result, import_buffer] = device.createBuffer(import_buffer_ci);
    if (ib_result != vk::Result::eSuccess) {
        ZC_LOG("import createBuffer FAILED %s", vk::to_string(ib_result).c_str());
        munmap(cpu, BandwidthBytes);
        close(buf_fd);
        return;
    }
    const auto import_requirements = device.getBufferMemoryRequirements(import_buffer);
    u32 import_type = UINT32_MAX;
    const u32 allowed = import_requirements.memoryTypeBits &
                        (props_result == vk::Result::eSuccess ? fd_props.memoryTypeBits : 0xffffffffu);
    for (u32 i = 0; i < 32; ++i) {
        if (allowed & (1u << i)) {
            import_type = i;
            break;
        }
    }
    vk::MemoryDedicatedAllocateInfo dedicated{.buffer = import_buffer};
    vk::ImportMemoryFdInfoKHR import_info{
        .pNext = &dedicated,
        .handleType = vk::ExternalMemoryHandleTypeFlagBits::eDmaBufEXT,
        .fd = dup(buf_fd),
    };
    vk::MemoryAllocateInfo import_alloc{
        .pNext = &import_info,
        .allocationSize = BandwidthBytes,
        .memoryTypeIndex = import_type == UINT32_MAX ? 0u : import_type,
    };
    auto [im_result, import_memory] = device.allocateMemory(import_alloc);
    ZC_LOG("import allocateMemory %s typeIndex=%u reqSize=%llu align=%llu",
           vk::to_string(im_result).c_str(), import_alloc.memoryTypeIndex,
           static_cast<unsigned long long>(import_requirements.size),
           static_cast<unsigned long long>(import_requirements.alignment));
    if (im_result != vk::Result::eSuccess) {
        device.destroyBuffer(import_buffer);
        munmap(cpu, BandwidthBytes);
        close(buf_fd);
        return;
    }
    if (device.bindBufferMemory(import_buffer, import_memory, 0) != vk::Result::eSuccess) {
        ZC_LOG("import bindBufferMemory FAILED");
    }

    HostBuffer staging{};
    HostBuffer device_local{};
    const bool have_staging =
        CreateBuffer(device, physical_device, BandwidthBytes,
                     vk::BufferUsageFlagBits::eTransferDst | vk::BufferUsageFlagBits::eTransferSrc,
                     vk::MemoryPropertyFlagBits::eHostVisible | vk::MemoryPropertyFlagBits::eHostCoherent,
                     false, staging, "staging");
    const bool have_device =
        CreateBuffer(device, physical_device, BandwidthBytes,
                     vk::BufferUsageFlagBits::eTransferDst | vk::BufferUsageFlagBits::eTransferSrc,
                     vk::MemoryPropertyFlagBits::eDeviceLocal, false, device_local, "device-local");
    vk::CommandPoolCreateInfo pool_ci{
        .flags = vk::CommandPoolCreateFlagBits::eTransient,
        .queueFamilyIndex = queue_family,
    };
    auto [pool_result, pool] = device.createCommandPool(pool_ci);
    auto [fence_result, fence] = device.createFence(vk::FenceCreateInfo{});
    if (have_staging && have_device && pool_result == vk::Result::eSuccess &&
        fence_result == vk::Result::eSuccess) {
        // 1. Content: GPU copies the imported buffer into staging; compare with the CPU view.
        double us = CopyAndWait(device, queue, pool, fence, import_buffer, staging.buffer, BandwidthBytes);
        size_t mismatches = 0;
        const u8* got = static_cast<const u8*>(staging.mapped);
        for (size_t i = 0; i < BandwidthBytes; i += 4096) {
            mismatches += (got[i] != static_cast<u8>(i >> 12) || got[i + 1] != 0x11) ? 1 : 0;
        }
        ZC_LOG("content check: copy %.0f us mismatches=%zu of %zu pages", us, mismatches,
               BandwidthBytes / 4096);
        // 2. Coherency: CPU rewrites the pattern (cached mapping, no DMA_BUF_IOCTL_SYNC),
        //    GPU copies again.
        for (size_t i = 0; i < BandwidthBytes; i += 4096) {
            cpu[i + 1] = 0x22;
            cpu[i + 2] = static_cast<u8>(~(i >> 12));
        }
        std::memset(staging.mapped, 0, 4096);
        us = CopyAndWait(device, queue, pool, fence, import_buffer, staging.buffer, BandwidthBytes);
        size_t stale = 0;
        for (size_t i = 0; i < BandwidthBytes; i += 4096) {
            stale += (got[i + 1] != 0x22 || got[i + 2] != static_cast<u8>(~(i >> 12))) ? 1 : 0;
        }
        ZC_LOG("coherency check (no sync): copy %.0f us stalePages=%zu of %zu -> %s", us, stale,
               BandwidthBytes / 4096, stale == 0 ? "COHERENT" : "STALE");
        // 3. GPU write into imported memory, CPU reads it back without maintenance.
        std::memset(staging.mapped, 0x77, 4096 * 16);
        us = CopyAndWait(device, queue, pool, fence, staging.buffer, import_buffer, 4096 * 16);
        size_t cpu_stale = 0;
        for (size_t i = 0; i < 4096 * 16; i += 4096) {
            cpu_stale += (cpu[i] != 0x77) ? 1 : 0;
        }
        ZC_LOG("gpu-write/cpu-read check: copy %.0f us stalePages=%zu of 16 -> %s", us, cpu_stale,
               cpu_stale == 0 ? "COHERENT" : "STALE");
        // 4. Bandwidth: imported -> device-local vs device-local -> device-local (3 runs each).
        double best_import = 1e18;
        double best_device = 1e18;
        for (int run = 0; run < 3; ++run) {
            best_import = std::min(best_import, CopyAndWait(device, queue, pool, fence, import_buffer,
                                                            device_local.buffer, BandwidthBytes));
            best_device = std::min(best_device, CopyAndWait(device, queue, pool, fence, staging.buffer,
                                                            device_local.buffer, BandwidthBytes));
        }
        ZC_LOG("bandwidth 64MiB copy: imported->device %.0f us (%.1f GB/s), hostcoherent->device %.0f us "
               "(%.1f GB/s)",
               best_import, BandwidthBytes / best_import / 1e3, best_device,
               BandwidthBytes / best_device / 1e3);
    } else {
        ZC_LOG("gpu stage skipped: staging=%d device=%d pool=%d fence=%d", have_staging ? 1 : 0,
               have_device ? 1 : 0, pool_result == vk::Result::eSuccess ? 1 : 0,
               fence_result == vk::Result::eSuccess ? 1 : 0);
    }
    (void)device.waitIdle();
    if (fence_result == vk::Result::eSuccess) {
        device.destroyFence(fence);
    }
    if (pool_result == vk::Result::eSuccess) {
        device.destroyCommandPool(pool);
    }
    DestroyBuffer(device, staging);
    DestroyBuffer(device, device_local);
    device.destroyBuffer(import_buffer);
    device.freeMemory(import_memory);
    munmap(cpu, BandwidthBytes);
    close(buf_fd);
}

} // namespace

void ExecutorZeroCopySpike(vk::PhysicalDevice physical_device, vk::Device device, vk::Queue queue,
                           u32 queue_family, bool has_fd_ext, bool has_dmabuf_ext) {
    if (::access("/data/data/app.lsx4.android/files/lsx4-home/run-diag-zero-copy-spike", F_OK) != 0) {
        return;
    }
    ZC_LOG("begin fdExt=%d dmabufExt=%d", has_fd_ext ? 1 : 0, has_dmabuf_ext ? 1 : 0);
    const auto memory_properties = physical_device.getMemoryProperties();
    for (u32 i = 0; i < memory_properties.memoryTypeCount; ++i) {
        ZC_LOG("memoryType[%u] flags=0x%x heap=%u", i,
               static_cast<u32>(memory_properties.memoryTypes[i].propertyFlags),
               memory_properties.memoryTypes[i].heapIndex);
    }
    KgslStage();
    DmaBufStage(physical_device, device, queue, queue_family, has_fd_ext, has_dmabuf_ext);
    ZC_LOG("end");
}

} // namespace Vulkan

#endif
