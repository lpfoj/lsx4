// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_protected_output_ticket.h"
#include "gen5_private_output_mappings.h"
#include "gen5_submission_retirement.h"
#include <memory>
#endif

#include <cstddef>
#include <cstdint>
#include <array>
#include <memory>
#include <span>
#include <string_view>
#include <vector>
#include "executor/ps5_desktop/agc_viewport_contract.h"
#include "executor/ps5_desktop/agc_color_metadata.h"
#include "executor/ps5_desktop/agc_color_targets.h"
#include "executor/ps5_desktop/agc_raster_domain.h"
#include "executor/ps5_desktop/agc_depth_attachment.h"
#include "executor/ps5_desktop/agc_htile_uniform.h"
#include "executor/ps5_desktop/gen5_preserved_ranges.h"

#ifdef __ANDROID__
struct ANativeWindow;

namespace Lsx4::Ps5Desktop {

struct Gen5ComputeProgramInfo;

struct VulkanAsyncPipelineStats {
    std::uint64_t compute_misses{};
    std::uint64_t cache_hits{};
    std::uint64_t fast_completed{};
    std::uint64_t optimized_queued{};
    std::uint64_t optimized_completed{};
    std::uint64_t published{};
    std::uint64_t optimized_replacements{};
    std::uint64_t build_failures{};
    std::uint64_t queue_drops{};
    std::uint64_t disk_cache_loads{};
    std::uint64_t disk_cache_writes{};
    std::uint64_t negative_cache_hits{};
};

struct VulkanDriverOptimizationStats {
    std::uint64_t enabled{};
    std::uint64_t pipeline_bind_attempts{};
    std::uint64_t pipeline_binds_elided{};
    std::uint64_t descriptor_bind_attempts{};
    std::uint64_t descriptor_binds_elided{};
    std::uint64_t push_constant_attempts{};
    std::uint64_t push_constants_elided{};
    std::uint64_t dynamic_state_commits{};
    std::uint64_t dynamic_state_full_replays{};
    std::uint64_t barriers_elided{};
    std::uint64_t render_scope_reuses{};
    std::uint64_t barrier_requests{};
    std::uint64_t barrier_batches{};
    std::uint64_t barrier_regions{};
    std::uint64_t barrier_regions_merged{};
    std::uint64_t transfer_requests{};
    std::uint64_t transfer_flushes{};
    std::uint64_t transfer_regions{};
    std::uint64_t transfer_copy_calls{};
    std::uint64_t queue_submits{};
    std::uint64_t queue_submit_logical_packets{};
    std::uint64_t queue_submit_command_buffers{};
    std::uint64_t queue_submit_calls_saved{};
    std::uint64_t queue_submit_forced_boundaries{};
    std::uint64_t vertex_bind_attempts{};
    std::uint64_t vertex_binds_elided{};
    std::uint64_t index_bind_attempts{};
    std::uint64_t index_binds_elided{};
};

struct VulkanMobileGpuStats {
    std::uint64_t effective_scale_percent{100};
    std::uint64_t max_gpu_backlog{};
    std::uint64_t coarse_rate_draws{};
    std::uint64_t fsr_frames{};
    std::uint64_t exact_surface_reuses{};
    std::uint64_t exact_surface_reuse_bytes{};
    std::uint64_t residency_gc_evictions{};
    std::uint64_t physical_drs_available{};
    std::uint64_t physical_scaled_draws{};
    std::uint64_t physical_scale_fallbacks{};
    std::uint64_t physical_resolve_blits{};
    std::uint64_t physical_pixels_saved{};
    std::uint64_t source_smaller_than_output_frames{};
    std::uint64_t scale_down_events{};
    std::uint64_t scale_up_events{};
};

struct VulkanReadbackBatchStats {
    std::uint64_t snapshots{};
    std::uint64_t ranges{};
    std::uint64_t copy_commands{};
    std::uint64_t copy_regions{};
    std::uint64_t retirement_waits{};
    std::uint64_t fallbacks{};
};

struct VulkanGen5GraphicsDraw {
    std::uint64_t target_address{};
    std::uint64_t index_address{};
    std::uint32_t target_width{};
    std::uint32_t target_height{};
    std::uint32_t target_tile_mode{};
    std::uint32_t target_format{};
    std::uint32_t target_number_type{};
    std::uint32_t target_channel_order{};
    std::uint32_t blend_control{};
    AgcViewportRegisters viewport_registers{};
    AgcColorMetadata color_metadata{};
    std::array<float, 4> blend_constants{};
    std::uint32_t color_write_mask{0xfu};
    std::uint32_t primitive_type{};
    std::uint32_t vertex_count{};
    std::uint32_t instance_count{1};
    std::uint32_t index_size{};
    bool indexed{};


    std::int32_t base_vertex{};
    AgcRasterDomain raster_domain{};
    bool native_raster_domain{};
    std::uint64_t vertex_shader_address{};
    std::uint64_t pixel_shader_address{};
    AgcDepthRegisters depth_registers{};
    AgcColorTargets color_targets{};
    std::uint32_t target_slot{};
#if defined(LSX4_PS5_IMMUTABLE_PIPELINE_MODULES)

    std::shared_ptr<const std::vector<std::uint32_t>> vertex_module_owner;
    std::shared_ptr<const std::vector<std::uint32_t>> pixel_module_owner;
#endif
};

using VulkanGen5ReadBytes =
    bool (*)(void*, std::uint64_t, void*, std::size_t);
using VulkanGen5WriteBytes =
    bool (*)(void*, std::uint64_t, const void*, std::size_t);


using VulkanGen5FillBytes =
    bool (*)(void*, std::uint64_t, const void*, std::size_t, std::size_t);

struct VulkanGuestVertex {
    float x{};
    float y{};
    float u{};
    float v{};
    std::uint32_t color{UINT32_C(0xffffffff)};
};

struct VulkanGuestDraw {
    std::uint64_t texture_key{};
    std::uint64_t texture_address{};
    std::uint64_t texture_signature{};
    std::uint32_t texture_width{};
    std::uint32_t texture_height{};
    std::uint32_t instance_count{1};
    bool require_target_source{};
    bool extended_blend_contract{};
    bool opaque{};
    bool premultiplied_alpha{};
    bool destination_source_alpha{};
    bool destination_inverse_source_alpha{};
    bool additive{};
    bool wave_effect{};
    bool repeat_texture{};
    bool nearest_texture{};
    std::array<float, 12> wave_parameters{
        0.00078125001164153218f,
        0.0013888889225199819f,
        0.016666000708937645f,
        0.10000000149011612f,
        0.30000001192092896f,
        0.30000001192092896f,
        3.0f, 4.0f, 7.0f, 20.0f, 0.0f,
        0.30000001192092896f};
    std::shared_ptr<const std::vector<std::uint8_t>> texture_rgba;
    std::vector<VulkanGuestVertex> vertices;
    std::vector<std::uint32_t> indices;
};

struct VulkanGuestPass {
    std::uint64_t target_key{};
    std::uint32_t clear_rgba{UINT32_C(0xff000000)};
    bool clear_target{};
    std::vector<VulkanGuestDraw> draws;
};

struct VulkanGuestFrame {
    std::uint64_t batch_id{};
    std::uint64_t base_batch_id{};
    std::uint64_t target_key{};
    std::size_t first_new_draw{};
    bool preserve_target{};
    bool clear_target{};
    std::uint32_t clear_rgba{UINT32_C(0xff000000)};
    std::uint32_t width{};
    std::uint32_t height{};
    std::vector<VulkanGuestDraw> draws;
    std::vector<VulkanGuestPass> passes;
};

bool PresentVulkanFrame(ANativeWindow* window,
                        const std::uint8_t* rgba,
                        std::size_t byte_count,
                        std::uint32_t width,
                        std::uint32_t height,
                        std::uint64_t frame_number);



bool PresentVulkanNativeScanout(ANativeWindow* window,std::uint64_t address,
    std::uint32_t width,std::uint32_t height,std::uint64_t pixel_format,
    VulkanGen5ReadBytes read_bytes,void* memory_context,std::uint64_t frame_number);

#if defined(LSX4_PS5_DESKTOP_PATH)
bool IsVulkanResidentScanoutSelected() noexcept;


bool PresentVulkanResidentScanout(ANativeWindow* window,std::uint64_t address,
    std::uint32_t width,std::uint32_t height,std::uint64_t pixel_format,
    VulkanGen5ReadBytes read_bytes,void* memory_context,std::uint64_t frame_number);
#if defined(LSX4_PS5_OWNED_FLIP_HANDOFF)
struct Gen5PreparedResidentScanout;
std::shared_ptr<Gen5PreparedResidentScanout> CaptureVulkanGen5ResidentScanout(
    ANativeWindow* window,std::uint64_t address,std::uint32_t width,std::uint32_t height,
    std::uint64_t pixel_format,VulkanGen5ReadBytes read_bytes,void* memory_context,
    Gen5SubmissionRetirement& retirement);
bool PresentVulkanGen5PreparedResidentScanout(
    const std::shared_ptr<Gen5PreparedResidentScanout>& frame,std::uint64_t frame_number);
#endif
#endif

bool PresentVulkanGuestFrame(ANativeWindow* window,
                             const VulkanGuestFrame& frame,
                             std::uint64_t frame_number);

bool EnsureVulkanPresenter(ANativeWindow* window);

bool TransferVulkanGen5Gds(std::uint32_t control, std::uint32_t command,
    std::uint64_t source, std::uint64_t destination,
    VulkanGen5ReadBytes read_bytes, VulkanGen5WriteBytes write_bytes,
    void* memory_context);



void SetVulkanSubmitLabel(const char* kind, std::uint64_t first,
                          std::uint64_t second, std::uint64_t third);






void BreakVulkanGen5DrawRun(std::uint32_t reason = 0u);



bool VulkanGen5DeferredColorsPending();
#if defined(LSX4_PS5_DESKTOP_PATH)
enum class Gen5ImageCreditReliefResult { NoWork, Published, Failed };
using VulkanGen5RelieveImageCreditPressure=Gen5ImageCreditReliefResult (*)(void*);
VulkanGen5RelieveImageCreditPressure ResolveVulkanGen5RelieveImageCreditPressure(
    VulkanGen5ReadBytes read,VulkanGen5WriteBytes write);



bool RetireVulkanGen5PipelineEvent();
bool OrderVulkanGen5PipelineEvent();





void FlushVulkanGen5DeferredColorsQueuedBoundary(VulkanGen5ReadBytes read_bytes,
                                                 VulkanGen5WriteBytes write_bytes,
                                                 void* memory_context);


Gen5SubmissionCapture CaptureVulkanGen5SubmissionRetirement(VulkanGen5ReadBytes read_bytes,
    VulkanGen5WriteBytes write_bytes, void* memory_context, Gen5SubmissionRetirement& retirement,
    bool submit_boundary = true);



bool TryVulkanGen5DisjointHostWrite(std::uint64_t address,std::size_t bytes,
    bool (*store_private_range)(void*),void* context);
bool CompleteVulkanGen5SuspendPoint(VulkanGen5ReadBytes read_bytes,
    VulkanGen5WriteBytes write_bytes, void* memory_context);
#endif

bool Ps5IndependentComputeDiagnosticEnabled();

bool Ps5TitleScopedDiagnosticEnabled(const char* marker_name);



void FlushVulkanGen5DeferredColors(VulkanGen5ReadBytes read_bytes,
                                   VulkanGen5WriteBytes write_bytes,
                                   void* memory_context);

bool ExecuteVulkanGen5ComputeBuffers(
    std::span<const std::uint32_t> spirv,
    const Gen5ComputeProgramInfo& program,
    const std::array<std::uint32_t, 3>& groups,
    VulkanGen5ReadBytes read_bytes,
    VulkanGen5WriteBytes write_bytes,
    void* memory_context,
    bool native_ps5_layout = false);

bool ExecuteVulkanGen5ComputeImages(
    std::span<const std::uint32_t> spirv,
    const Gen5ComputeProgramInfo& program,
    const std::array<std::uint32_t, 3>& groups,
    VulkanGen5ReadBytes read_bytes,
    VulkanGen5WriteBytes write_bytes,
    void* memory_context,
    bool native_ps5_layout = false);

bool ExecuteVulkanGen5Graphics(
    std::span<const std::uint32_t> vertex_spirv,
    const Gen5ComputeProgramInfo& vertex_program,
    std::span<const std::uint32_t> pixel_spirv,
    const Gen5ComputeProgramInfo& pixel_program,
    const VulkanGen5GraphicsDraw& draw,
    VulkanGen5ReadBytes read_bytes,
    VulkanGen5WriteBytes write_bytes,
    void* memory_context,
    VulkanGen5FillBytes fill_bytes = nullptr);

std::uint64_t GetVulkanPresentCount();

void RecordGameFrame();
std::uint64_t GetGameFrameCount();

std::uint64_t ExchangeGameFrameMaxIntervalNs();

void ConfigureVulkanPipelineCacheIdentity(
    std::string_view root_directory,
    std::string_view title_id);
#if defined(LSX4_PS5_DESKTOP_PATH)



void SetVulkanArmGpuFastPathEnabled(bool enabled);
bool IsVulkanArmGpuFastPathEnabled();
#endif
void SetVulkanDriverOptimizationEnabled(bool enabled);
void SetVulkanReadbackBatchingEnabled(bool enabled);
void SetVulkanAsyncPipelineEnabled(bool enabled);
void SetVulkanMobileGpuEnabled(bool enabled);
void SetVulkanCoarseFragmentShadingEnabled(bool enabled);
void SetVulkanMaxAnisotropy(std::uint32_t max_anisotropy);
bool IsVulkanDriverOptimizationEnabled();
bool IsVulkanReadbackBatchingEnabled();
bool IsVulkanAsyncPipelineEnabled();
bool IsVulkanMobileGpuEnabled();
bool IsVulkanCoarseFragmentShadingEnabled();
std::uint32_t GetVulkanEffectiveAnisotropy();
VulkanDriverOptimizationStats GetVulkanDriverOptimizationStats();
VulkanAsyncPipelineStats GetVulkanAsyncPipelineStats();
VulkanMobileGpuStats GetVulkanMobileGpuStats();
VulkanReadbackBatchStats GetVulkanReadbackBatchStats();
void ResetVulkanDriverOptimizationStats();
void ResetVulkanAsyncPipelineStats();
void ResetVulkanMobileGpuStats();
void ResetVulkanReadbackBatchStats();

void ResetVulkanPresenter();




using VulkanGen5ReadPreservedBytes = bool (*)(void*, std::uint64_t,
    std::span<std::uint8_t>, std::span<const Gen5PendingRetileRun>,
    std::span<std::uint8_t>);
VulkanGen5ReadPreservedBytes ResolveVulkanGen5ReadPreservedBytes(VulkanGen5ReadBytes read);

#if defined(LSX4_PS5_DESKTOP_PATH)
class Gen5CanonicalImageUpdate;
class Gen5DeferredOutputSource;
class Gen5QueuedOutputSource;



using VulkanGen5CapturePrivateProducer = bool (*)(void*, std::uint64_t,
    std::span<std::uint8_t>, Gen5PrivateOutputMappings::ProducerReceipt&);
bool Ps5GpuOwnedOutputCovers(std::uint64_t address, std::size_t bytes);
VulkanGen5CapturePrivateProducer ResolveVulkanGen5CapturePrivateProducer(
    VulkanGen5ReadBytes read, VulkanGen5WriteBytes write);




using VulkanGen5CaptureOverwriteProducer = bool (*)(void*, std::uint64_t,
    std::size_t, Gen5PrivateOutputMappings::ProducerReceipt&);
VulkanGen5CaptureOverwriteProducer ResolveVulkanGen5CaptureOverwriteProducer(
    VulkanGen5ReadBytes read, VulkanGen5WriteBytes write);



using VulkanGen5ComparePrivateProducer = bool (*)(void*, std::uint64_t,
    std::span<const std::uint8_t>, Gen5PrivateOutputMappings::ProducerReceipt&);
VulkanGen5ComparePrivateProducer ResolveVulkanGen5ComparePrivateProducer(
    VulkanGen5ReadBytes read, VulkanGen5WriteBytes write);



using VulkanGen5InheritPrivateProducer = bool (*)(void*, const Gen5ProtectedOutputTicket&,
    Gen5PrivateOutputMappings::ProducerReceipt&);
VulkanGen5InheritPrivateProducer ResolveVulkanGen5InheritPrivateProducer(
    VulkanGen5ReadBytes read, VulkanGen5WriteBytes write);
struct Gen5QueuedOutputRequest {
    Gen5PrivateOutputMappings::ProducerReceipt producer;
    std::shared_ptr<const Gen5CanonicalImageUpdate> plan;
    std::shared_ptr<Gen5QueuedOutputSource> source;
    void (*split)(unsigned,unsigned,void*,void(*)(void*,unsigned,unsigned)){};
};
inline constexpr std::size_t Gen5MaxQueuedOutputs = 11u;




using VulkanGen5CommitQueuedOutputs = Gen5DeferOutputResult (*)(void*,
    std::span<const Gen5QueuedOutputRequest>, std::span<Gen5ProtectedOutputTicket>);
VulkanGen5CommitQueuedOutputs ResolveVulkanGen5CommitQueuedOutputs(
    VulkanGen5ReadBytes read, VulkanGen5WriteBytes write);


using VulkanGen5DeferRetiredOutput = Gen5DeferOutputResult (*)(void*, std::uint64_t,
    std::shared_ptr<const Gen5CanonicalImageUpdate>, std::span<const std::uint8_t>,
    Gen5ProtectedOutputTicket&);
using VulkanGen5CheckProtectedOutput = bool (*)(void*, const Gen5ProtectedOutputTicket&);


using VulkanGen5CheckPrivateRange = bool (*)(void*, std::uint64_t, std::size_t);
VulkanGen5CheckPrivateRange ResolveVulkanGen5CheckPrivateRange(VulkanGen5ReadBytes read,
    VulkanGen5WriteBytes write);


using VulkanGen5AcquireGpuOnlyRange = std::shared_ptr<const void> (*)(void*, std::uint64_t, std::size_t);
VulkanGen5AcquireGpuOnlyRange ResolveVulkanGen5AcquireGpuOnlyRange(VulkanGen5ReadBytes read,
    VulkanGen5WriteBytes write);
using VulkanGen5DeferGpuOutput = Gen5DeferOutputResult (*)(void*, std::uint64_t,
    std::shared_ptr<const Gen5CanonicalImageUpdate>, std::shared_ptr<Gen5DeferredOutputSource>,
    Gen5ProtectedOutputTicket&);
VulkanGen5DeferGpuOutput ResolveVulkanGen5DeferGpuOutput(
    VulkanGen5ReadBytes read, VulkanGen5WriteBytes write);
VulkanGen5DeferRetiredOutput ResolveVulkanGen5DeferRetiredOutput(
    VulkanGen5ReadBytes read, VulkanGen5WriteBytes write);
VulkanGen5CheckProtectedOutput ResolveVulkanGen5CheckProtectedOutput(VulkanGen5ReadBytes read);



using VulkanGen5UpdateCanonicalImage = bool (*)(void*, std::uint64_t,
    const Gen5CanonicalImageUpdate&, std::span<const std::uint8_t>,
    std::span<std::uint8_t>, void (*)(unsigned, unsigned, void*, void (*)(void*, unsigned, unsigned)));
VulkanGen5UpdateCanonicalImage ResolveVulkanGen5UpdateCanonicalImage(
    VulkanGen5ReadBytes read, VulkanGen5WriteBytes write);



using VulkanGen5CompareBytes = bool (*)(void*, std::uint64_t, std::span<const std::uint8_t>);
VulkanGen5CompareBytes ResolveVulkanGen5CompareBytes(VulkanGen5ReadBytes read);
struct Gen5MemoryContentProof;
using VulkanGen5CompareRetainedBytes = bool (*)(void*, std::uint64_t,
    std::span<const std::uint8_t>, Gen5MemoryContentProof&);


VulkanGen5CompareRetainedBytes ResolveVulkanGen5CompareRetainedBytes(VulkanGen5ReadBytes read);



using VulkanGen5CompareRetainedWindow = bool (*)(void*, std::uint64_t, std::size_t,
    std::size_t, std::span<const std::uint8_t>, Gen5MemoryContentProof&);
VulkanGen5CompareRetainedWindow ResolveVulkanGen5CompareRetainedWindow(VulkanGen5ReadBytes read);


VulkanGen5CompareRetainedBytes ResolveVulkanGen5CompareFreshRetainedBytes(VulkanGen5ReadBytes read);
VulkanGen5CompareRetainedWindow ResolveVulkanGen5CompareFreshRetainedWindow(VulkanGen5ReadBytes read);


using VulkanGen5ReadSourceWindow = bool (*)(void*, std::uint64_t, std::size_t,
    std::size_t, void*, std::size_t);
VulkanGen5ReadSourceWindow ResolveVulkanGen5ReadSourceWindow(VulkanGen5ReadBytes read);
#endif

}
#endif
