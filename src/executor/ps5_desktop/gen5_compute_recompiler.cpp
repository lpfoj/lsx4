#include "executor/ps5_desktop/gen5_compute_recompiler.h"
#include "executor/ps5_desktop/gen5_spirv_loop_contract.h"
#include "executor/ps5_desktop/gen5_shader_abi.h"
#include "executor/ps5_desktop/gen5_parallel_buffer_load.h"
#include "executor/ps5_desktop/gen5_compute_lds.h"
#include "executor/ps5_desktop/gen5_shader_reuse_key.h"
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "executor/ps5_desktop/gen5_compile_artifact_optimization.h"
#include "executor/ps5_desktop/gen5_shader_code_footprint.h"
#include "executor/ps5_desktop/gen5_pinned_cache_budget.h"
#if defined(LSX4_PS5_COMPACT_RESOURCE_PLAN)
#include "executor/ps5_desktop/gen5_resource_scalar_plan.h"
#endif
#include "graphics/shader/recompiler/ShaderDecoder.h"
#endif

#include "graphics/shader/recompiler/ShaderRecompiler.h"
#include "graphics/shader/recompiler/SpirvEmitter.h"
#include "graphics/shader/recompiler/BvhDescriptor.h"
#include "graphics/shader/pixelParameterContract.h"

#include <algorithm>
#include <bit>
#include <iterator>
#include <list>
#include <mutex>
#include <unordered_map>
#if defined(LSX4_PS5_DESKTOP_PATH) && defined(__ANDROID__)
#include <android/log.h>
#include <atomic>
#endif

namespace Lsx4::Ps5Desktop {

namespace {
#if defined(LSX4_PS5_DESKTOP_PATH) && defined(__ANDROID__)
bool ShaderReuseAuditSelected(const Gen5ComputeCompileRequest& request) {
    return request.audit_shader_reuse && request.stage == Gen5ShaderStage::Vertex;
}





void AuditColdShader(const Gen5ComputeCompileRequest& request,
                     const std::vector<std::uint32_t>& spirv) {
    if (!ShaderReuseAuditSelected(request)) return;
    static std::mutex audit_mutex;
    const std::lock_guard lock{audit_mutex};
    struct Slot {
        std::uint64_t address{};
        unsigned records{};
        std::vector<std::uint64_t> key;
        std::vector<std::uint32_t> code, spirv;
    };
    static std::array<Slot, 8> slots;
    auto found = std::find_if(slots.begin(), slots.end(), [&](const auto& slot) {
        return slot.address == request.shader_address;
    });
    if (found == slots.end()) {
        found = std::find_if(slots.begin(), slots.end(), [](const auto& slot) { return slot.address == 0u; });
        if (found == slots.end() || request.shader_address == 0u) return;
        found->address = request.shader_address;
    }
    auto& records = found->records;
    auto& previous_key = found->key;
    auto& previous_code = found->code;
    auto& previous_spirv = found->spirv;
    if (records >= 32u) return;
    const auto key = Gen5ShaderReuseKey(request);
    const bool same_code = previous_code.size() == request.code.size() &&
        std::equal(previous_code.begin(), previous_code.end(), request.code.begin());
    __android_log_print(ANDROID_LOG_INFO, "LSX4-PS5-AUDIT",
        "cold n=%u shader=%llx code_words=%zu spv_words=%zu same_code=%u same_spv=%u same_key=%u key_words=%zu embedded=%u attributes=%zu",
        records, static_cast<unsigned long long>(request.shader_address), request.code.size(),
        spirv.size(), same_code ? 1u : 0u, previous_spirv == spirv ? 1u : 0u,
        previous_key == key ? 1u : 0u, key.size(), request.vertex_fetch.embedded ? 1u : 0u,
        request.vertex_fetch.attributes.size());
    unsigned differences{};
    for (std::size_t i = 0; i < std::min(key.size(), previous_key.size()); ++i) {
        if (key[i] != previous_key[i] && differences++ < 8u)
            __android_log_print(ANDROID_LOG_INFO, "LSX4-PS5-AUDIT",
                "key-diff n=%u index=%zu old=%llx new=%llx", records, i,
                static_cast<unsigned long long>(previous_key[i]),
                static_cast<unsigned long long>(key[i]));
    }
    for (std::size_t i = 0; i < std::min<std::size_t>(request.vertex_fetch.attributes.size(), 8u); ++i) {
        const auto& a = request.vertex_fetch.attributes[i];
        __android_log_print(ANDROID_LOG_INFO, "LSX4-PS5-AUDIT",
            "fetch n=%u attribute=%zu descriptor=%08x/%08x/%08x/%08x route=%u/%u/%u/%u",
            records, i, a.descriptor[0], a.descriptor[1], a.descriptor[2], a.descriptor[3],
            a.semantic, a.register_start, a.components, a.fetch_index);
    }
    previous_key = key;
    previous_code.assign(request.code.begin(), request.code.end());
    previous_spirv = spirv;
    ++records;
}
#endif







class Gen5ShaderReuseCache {
    using Result = Libs::Graphics::ShaderRecompiler::CompileResult;
    struct Entry {
        std::vector<std::uint64_t> key;
        std::vector<std::uint32_t> code;
        Result compiled;
        std::uint32_t lds_bytes{};
#if defined(LSX4_PS5_DESKTOP_PATH) && defined(LSX4_PS5_COMPACT_RESOURCE_PLAN)
        std::optional<Gen5ResourceScalarPlan> resource_plan;
#endif
#if defined(LSX4_PS5_DESKTOP_PATH)
        bool optimized_spirv{};
        std::size_t certified_code_words{};
#endif
        std::uint64_t hash{};
        std::size_t bytes{};
    };
    static constexpr std::size_t kMaxEntries = 1024u;
    static constexpr std::size_t kMaxSpecializations = 8u;
    static constexpr std::size_t kMaxBytes = std::size_t{96} << 20u;
    std::mutex mutex;
#if defined(LSX4_PS5_DESKTOP_PATH)
    using StoredEntry = std::shared_ptr<const Entry>;
    Gen5PinnedCacheBudget live_budget{kMaxBytes,kMaxEntries};
    static const Entry& Contents(const StoredEntry& entry) { return *entry; }
#else
    using StoredEntry = Entry;
    static const Entry& Contents(const StoredEntry& entry) { return entry; }
#endif
    std::list<StoredEntry> entries;
    std::unordered_multimap<std::uint64_t, typename std::list<StoredEntry>::iterator> index;
    std::size_t bytes{};

    static std::uint64_t Hash(const std::vector<std::uint64_t>& key,
                              std::span<const std::uint32_t> code
#if defined(LSX4_PS5_DESKTOP_PATH)
                              , bool sparse = false
#endif
                              ) {
#if defined(LSX4_PS5_DESKTOP_PATH)
        if (sparse) return Gen5SparseShaderLookupHash(key, code);
#endif
        std::uint64_t hash = UINT64_C(1469598103934665603);
        const auto mix = [&](const std::uint64_t value) {
            hash ^= value;
            hash *= UINT64_C(1099511628211);
        };
        for (const auto word : key) mix(word);
        mix(code.size());
        for (const auto word : code) mix(word);
        return hash;
    }

public:
#if defined(LSX4_PS5_DESKTOP_PATH)





    class BorrowedProgram {
        friend class Gen5ShaderReuseCache;
        std::unique_lock<std::mutex> lock_;
        const decltype(Result::program)* program_{};
    public:
        explicit operator bool() const noexcept { return program_ != nullptr; }
        const auto& Get() const noexcept { return *program_; }
    };
#endif
    bool Find(const Gen5ComputeCompileRequest& request, Result& result, std::uint32_t& lds_bytes
#if defined(LSX4_PS5_DESKTOP_PATH)
              , BorrowedProgram& borrowed, bool* optimized_spirv = nullptr
#endif
              ) {
        if (request.disable_shader_reuse) return false;
        const auto key = Gen5ShaderReuseKey(request);
        const auto hash = Hash(key,
#if defined(LSX4_PS5_DESKTOP_PATH)
            request.certified_vertex_program_identity ? std::span<const std::uint32_t>{} :
#endif
            request.code
#if defined(LSX4_PS5_DESKTOP_PATH)
            , request.sparse_shader_lookup
#endif
            );
#if defined(LSX4_PS5_DESKTOP_PATH)


        if (borrowed) return false;
        std::unique_lock lock{mutex};
#else
        const std::lock_guard lock{mutex};
#endif
        const auto [first, last] = index.equal_range(hash);
#if defined(LSX4_PS5_DESKTOP_PATH) && defined(__ANDROID__)
        static unsigned audit_finds{};
        const bool audit = ShaderReuseAuditSelected(request) && audit_finds < 128u;
        if (audit) {
            ++audit_finds;
            std::size_t same_address{}, same_key{}, same_code{};
            for (const auto& stored : entries) {
                const auto& entry = Contents(stored);
                if (entry.key.size() < 2u || entry.key[1] != request.shader_address) continue;
                ++same_address;
                if (entry.key == key) ++same_key;
                if (entry.code.size() == request.code.size() &&
                    std::equal(entry.code.begin(), entry.code.end(), request.code.begin())) ++same_code;
            }
            __android_log_print(ANDROID_LOG_INFO, "LSX4-PS5-AUDIT",
                "find n=%u entries=%zu bytes=%zu hash_candidates=%zu same_address=%zu same_key=%zu same_code=%zu",
                audit_finds, entries.size(), bytes, static_cast<std::size_t>(std::distance(first, last)),
                same_address, same_key, same_code);
        }
#endif
        for (auto candidate = first; candidate != last; ++candidate) {
            const auto at = candidate->second;
            const auto& entry = Contents(*at);
            const auto compared_words =
#if defined(LSX4_PS5_DESKTOP_PATH)
                request.certified_vertex_program_identity && entry.certified_code_words
                    ? entry.certified_code_words :
#endif
                entry.code.size();
            if (entry.key != key || entry.code.size() != request.code.size() ||
                !std::equal(entry.code.begin(), entry.code.begin() + compared_words, request.code.begin())) continue;
            namespace IR = Libs::Graphics::ShaderRecompiler::IR;
            IR::SrtRuntime runtime;
            runtime.user_data = {request.user_data.data(),
                std::min<std::size_t>(request.user_data_count, request.user_data.size())};
            runtime.shader_base = request.shader_address;
            runtime.read_memory = request.read_memory;
            runtime.userdata = request.read_memory_context;
            IR::ResourceSnapshot resources;
            std::string error;
#if defined(LSX4_PS5_DESKTOP_PATH)
            bool materialized{};
            {
                const bool has_reads = !entry.compiled.program.srt.reads.empty() ||
                    !entry.compiled.program.srt.dynamic_reads.empty();
                Gen5ShaderReadEpochScope epoch{has_reads ? request.shader_read_epoch_context : nullptr,
                    request.begin_shader_read_epoch, request.end_shader_read_epoch};
#if defined(LSX4_PS5_COMPACT_RESOURCE_PLAN)
                const auto& materialization_program = entry.resource_plan && request.immutable_spirv_output
                    ? entry.resource_plan->ProgramView() : entry.compiled.program;
                materialized = IR::MaterializeResources(materialization_program, runtime, resources, &error);
#else
                materialized = IR::MaterializeResources(entry.compiled.program, runtime, resources, &error);
#endif
            }
            const bool specialized = materialized &&
                IR::ValidateResourceSpecialization(entry.compiled.program, resources, &error);
#if defined(__ANDROID__)
            if (audit && !specialized)
                __android_log_print(ANDROID_LOG_INFO, "LSX4-PS5-AUDIT",
                    "reject n=%u materialized=%u error=%s", audit_finds,
                    materialized ? 1u : 0u, error.c_str());
#endif
            if (!specialized) continue;
#if defined(__ANDROID__)
            static unsigned certified_reports{};
            if (request.audit_shader_reuse && request.certified_vertex_program_identity &&
                entry.certified_code_words && certified_reports < 16u) {
                ++certified_reports;
                __android_log_print(ANDROID_LOG_INFO, "LSX4-PS5-AUDIT",
                    "certified-vertex-reuse shader=%llx compared_words=%zu window_words=%zu tail_changed=%u fresh_specialization=1",
                    static_cast<unsigned long long>(request.shader_address), entry.certified_code_words,
                    request.code.size(), std::equal(entry.code.begin(), entry.code.end(), request.code.begin()) ? 0u : 1u);
            }
#endif
#else
            if (!IR::MaterializeResources(entry.compiled.program, runtime, resources, &error) ||
                !IR::ValidateResourceSpecialization(entry.compiled.program, resources, &error)) continue;
#endif


#if !defined(LSX4_PS5_DESKTOP_PATH)
            result.program = entry.compiled.program;
#endif
#if defined(LSX4_PS5_DESKTOP_PATH)
            if (request.immutable_spirv_output) {
                *request.immutable_spirv_output = {*at, &entry.compiled.spirv};
                if (request.immutable_code_output &&
                        std::equal(entry.code.begin(),entry.code.end(),request.code.begin()))
                    *request.immutable_code_output = {*at, &entry.code};
            } else
#endif
            result.spirv = entry.compiled.spirv;
            result.resources = std::move(resources);
            lds_bytes = entry.lds_bytes;
#if defined(LSX4_PS5_DESKTOP_PATH)
            if (optimized_spirv != nullptr) *optimized_spirv = entry.optimized_spirv;
#endif
            entries.splice(entries.begin(), entries, at);
#if defined(LSX4_PS5_DESKTOP_PATH)


            borrowed.program_ = &entry.compiled.program;
            borrowed.lock_ = std::move(lock);
#endif
            return true;
        }
        return false;
    }
    void Insert(const Gen5ComputeCompileRequest& request, const Result& result,
                std::uint32_t lds_bytes
#if defined(LSX4_PS5_DESKTOP_PATH)
                , bool optimized_spirv = false, std::size_t certified_code_words = 0u
#endif
                ) {
#if defined(LSX4_PS5_DESKTOP_PATH) && defined(__ANDROID__)
        static std::atomic<unsigned> audit_inserts{};
        if (ShaderReuseAuditSelected(request) &&
            audit_inserts.fetch_add(1u, std::memory_order_relaxed) < 128u) {
            std::size_t count{};
            for (const auto& block : result.program.blocks) count += block.instructions.size();
            __android_log_print(ANDROID_LOG_INFO, "LSX4-PS5-AUDIT",
                "insert code=%zu spv=%zu blocks=%zu provenance=%zu instructions=%zu disabled=%u",
                request.code.size(), result.spirv.size(), result.program.blocks.size(),
                result.program.provenance.values.size(), count, request.disable_shader_reuse ? 1u : 0u);
        }
#endif
        if (request.disable_shader_reuse || request.code.empty() || request.code.size() >
#if defined(LSX4_PS5_DESKTOP_PATH)



            32768u ||
#else
            4096u ||
#endif
            result.spirv.empty() || result.spirv.size() > 1048576u ||
            result.program.blocks.size() > 4096u || result.program.provenance.values.size() > 65536u) return;
        std::size_t instructions{};
        for (const auto& block : result.program.blocks) instructions += block.instructions.size();
        if (instructions > 16384u) return;
        Entry next;
        next.key = Gen5ShaderReuseKey(request);
        next.code.assign(request.code.begin(), request.code.end());
        next.compiled.program = result.program;
        next.compiled.spirv = result.spirv;
        next.lds_bytes = lds_bytes;
#if defined(LSX4_PS5_DESKTOP_PATH)
        next.optimized_spirv = optimized_spirv;
        if (request.certified_vertex_program_identity && certified_code_words <= next.code.size())
            next.certified_code_words = certified_code_words;
#endif
        next.hash = Hash(next.key,
#if defined(LSX4_PS5_DESKTOP_PATH)
            request.certified_vertex_program_identity ? std::span<const std::uint32_t>{} :
#endif
            std::span<const std::uint32_t>{next.code}
#if defined(LSX4_PS5_DESKTOP_PATH)
            , request.sparse_shader_lookup
#endif
            );
        next.bytes = next.code.size() * 4u + next.compiled.spirv.size() * 4u +
                     next.key.size() * 8u + instructions * 128u;
#if defined(LSX4_PS5_DESKTOP_PATH) && defined(LSX4_PS5_COMPACT_RESOURCE_PLAN)
        if (request.immutable_spirv_output) {
            next.resource_plan = Gen5ResourceScalarPlan::Build(next.compiled.program);
            if (next.resource_plan) {
                next.bytes += next.resource_plan->Bytes();
#if defined(__ANDROID__)
                static std::atomic<unsigned> resource_plan_logs{};
                if (resource_plan_logs.fetch_add(1u, std::memory_order_relaxed) < 32u)
                    __android_log_print(ANDROID_LOG_INFO,"LSX4-PS5-GFX",
                        "resource-scalar-plan stage=%u values=%zu->%zu bytes=%zu original-evaluator=1 fresh-bindings=1 original-specialization=1",
                        unsigned(request.stage), next.compiled.program.provenance.values.size(),
                        next.resource_plan->ProgramView().provenance.values.size(), next.resource_plan->Bytes());
#endif
            }
        }
#endif
        const std::lock_guard lock{mutex};
        if (const auto [first, last] = index.equal_range(next.hash);
            static_cast<std::size_t>(std::distance(first, last)) >= kMaxSpecializations) {
            bytes -= Contents(*first->second).bytes;
            entries.erase(first->second);
            index.erase(first);
        }
#if defined(LSX4_PS5_DESKTOP_PATH)
        while (!entries.empty() && !live_budget.CanAdmit(next.bytes)) {
            const auto victim = std::prev(entries.end());
            const auto& old = Contents(*victim);
            const auto [first,last] = index.equal_range(old.hash);
            for (auto at=first;at!=last;++at) if (at->second==victim) { index.erase(at);break; }
            bytes -= old.bytes;
            entries.erase(victim);
        }
        const auto next_bytes = next.bytes;
        auto owner = live_budget.Make(std::move(next),next_bytes);
        if (!owner) return;
        bytes += owner->bytes;
        entries.push_front(std::move(owner));
        if (request.immutable_spirv_output) {
            const auto& entry = *entries.front();
            *request.immutable_spirv_output = {entries.front(), &entry.compiled.spirv};
            if (request.immutable_code_output)
                *request.immutable_code_output = {entries.front(), &entry.code};
        }
#else
        bytes += next.bytes;
        entries.push_front(std::move(next));
#endif
        index.emplace(Contents(entries.front()).hash, entries.begin());

        while (entries.size() > 1u && (entries.size() > kMaxEntries || bytes > kMaxBytes)) {
            const auto victim = std::prev(entries.end());
            const auto& old = Contents(*victim);
            const auto [first, last] = index.equal_range(old.hash);
            for (auto at = first; at != last; ++at) {
                if (at->second == victim) {
                    index.erase(at);
                    break;
                }
            }
            bytes -= old.bytes;
            entries.erase(victim);
        }
#if defined(LSX4_PS5_DESKTOP_PATH) && defined(__ANDROID__)
        if (request.code.size() > 4096u) {
            static std::atomic<unsigned> reported{};
            if (reported.fetch_add(1u, std::memory_order_relaxed) < 8u)
                __android_log_print(ANDROID_LOG_INFO, "LSX4-PS5-GFX",
                    "large-shader-cache admitted code_words=%zu instructions=%zu owned_estimate=%zu max_words=32768",
                    request.code.size(), instructions, bytes);
        }
#endif
    }
};
Gen5ShaderReuseCache gen5_shader_reuse;







class Gen5RejectedCompileMemo {
public:
    struct Read {
        std::uint64_t address{};
        std::uint32_t value{};
        bool ok{};
    };
    struct Recorder {
        Gen5ReadMemory read{};
        void* context{};
        std::vector<Read> reads;
        static bool Record(void* self, std::uint64_t address, std::uint32_t* value) {
            auto& recorder = *static_cast<Recorder*>(self);
            const bool ok = recorder.read(recorder.context, address, value);
            if (recorder.reads.size() < kMaxReads) recorder.reads.push_back({address, ok ? *value : 0u, ok});
            else recorder.overflow = true;
            return ok;
        }
        bool overflow{};
    };
    bool Find(const Gen5ComputeCompileRequest& request, std::string& error) {
        if (request.disable_shader_reuse) return false;
        const auto key = Key(request, false);
        const auto static_key = Key(request, true);
        std::vector<Entry> candidates;
        {
            const std::lock_guard lock{mutex};
            for (const auto& entry : entries)
                if (entry.key == (entry.static_only ? static_key : key) &&
                    entry.code.size() == request.code.size() &&
                    std::equal(entry.code.begin(), entry.code.end(), request.code.begin()))
                    candidates.push_back(entry);
        }
        for (const auto& candidate : candidates) {
            bool same = true;
            for (const auto& read : candidate.reads) {
                std::uint32_t value{};
                const bool ok = request.read_memory != nullptr &&
                    request.read_memory(request.read_memory_context, read.address, &value);
                if (ok != read.ok || (ok && value != read.value)) {
                    same = false;
                    break;
                }
            }
            if (same) {
                error = candidate.error;
                return true;
            }
        }
        return false;
    }
    void Insert(const Gen5ComputeCompileRequest& request, const Recorder& recorder,
                const bool runtime_inputs_reached, const std::string& error) {
        if (request.disable_shader_reuse || recorder.overflow || request.code.size() > 4096u) return;
        const bool static_only = !runtime_inputs_reached && recorder.reads.empty();
        Entry next{Key(request, static_only), {request.code.begin(), request.code.end()},
                   recorder.reads, error, static_only};
        const std::lock_guard lock{mutex};
        entries.push_front(std::move(next));
        while (entries.size() > 32u) entries.pop_back();
    }

private:
    static constexpr std::size_t kMaxReads = 16384u;
    struct Entry {
        std::vector<std::uint64_t> key;
        std::vector<std::uint32_t> code;
        std::vector<Read> reads;
        std::string error;
        bool static_only{};
    };
    static std::vector<std::uint64_t> Key(const Gen5ComputeCompileRequest& request, const bool static_only) {
        auto key = Gen5ShaderReuseKey(request);
        if (static_only) return key;
        const auto count = std::min<std::size_t>(request.user_data_count, request.user_data.size());
        key.insert(key.end(), request.user_data.begin(), request.user_data.begin() + count);
        return key;
    }
    std::mutex mutex;
    std::list<Entry> entries;
};
Gen5RejectedCompileMemo gen5_rejected_compiles;
}

bool TryCompileGen5Compute(
    const Gen5ComputeCompileRequest& request,
    std::vector<std::uint32_t>& spirv,
    Gen5ComputeProgramInfo* const program_info,
    std::string& error) {
#if defined(LSX4_PS5_DESKTOP_PATH)
    if (request.immutable_spirv_output) request.immutable_spirv_output->reset();
    if (request.immutable_code_output) request.immutable_code_output->reset();
#endif
    using namespace Libs::Graphics;
    if (request.pixel_alpha_blend_source > 3u ||
        (request.pixel_alpha_blend_source != 0u &&
         (request.stage != Gen5ShaderStage::Pixel || !request.pixel_dual_source_blending))) {
        error = "invalid logical-alpha secondary-export request";
        return false;
    }

    ShaderComputeInputInfo input{};
    input.threads_num[0] = request.local_size[0];
    input.threads_num[1] = request.local_size[1];
    input.threads_num[2] = request.local_size[2];
    input.group_id[0] = request.compute_group_id[0];
    input.group_id[1] = request.compute_group_id[1];
    input.group_id[2] = request.compute_group_id[2];
    input.thread_ids_num = request.compute_thread_ids_num;
    input.workgroup_register =
        request.compute_workgroup_register;
    input.tg_size_en = request.compute_tg_size_en;
    input.dispatch_thread_dimensions =
        request.dispatch_thread_dimensions;
    input.dispatch_threads_num[0] =
        request.dispatch_threads[0];
    input.dispatch_threads_num[1] =
        request.dispatch_threads[1];
    input.dispatch_threads_num[2] =
        request.dispatch_threads[2];
    input.wave_size = request.wave_size;
    ShaderVertexInputInfo vertex_input{};
    if (request.vertex_fetch.embedded) {
        if (request.stage != Gen5ShaderStage::Vertex ||
            request.vertex_fetch.attributes.empty() ||
            request.vertex_fetch.attributes.size() > ShaderVertexInputInfo::RES_MAX) {
            error = "invalid embedded vertex fetch request";
            return false;
        }
        vertex_input.fetch_embedded = true;
        vertex_input.fetch_attrib_reg = request.vertex_fetch.attrib_reg;
        vertex_input.fetch_buffer_reg = request.vertex_fetch.buffer_reg;
        vertex_input.resources_num = request.vertex_fetch.attributes.size();
        for (std::size_t i=0;i<request.vertex_fetch.attributes.size();++i) {
            const auto& attribute = request.vertex_fetch.attributes[i];
            std::copy(attribute.descriptor.begin(), attribute.descriptor.end(), vertex_input.resources[i].fields);
            auto& destination = vertex_input.resources_dst[i];
            destination.attr_id = attribute.semantic;
            destination.register_start = attribute.register_start;
            destination.registers_num = attribute.components;
            destination.fetch_index = attribute.fetch_index;
        }
    }
    ShaderPixelInputInfo pixel_input{};
    pixel_input.input_num =
        std::min<std::uint32_t>(request.pixel_input_count, 32u);
    std::copy_n(
        request.pixel_interpolator_settings.begin(),
        pixel_input.input_num,
        pixel_input.interpolator_settings);
    const auto active_pixel_inputs =
        request.pixel_input_enable & request.pixel_input_address;
    pixel_input.ps_barycentric_address = request.pixel_input_address & 0xffu;
    pixel_input.ps_barycentric_enable = active_pixel_inputs & 0xffu;
    pixel_input.ps_pos_x =
        (active_pixel_inputs & UINT32_C(0x00000100)) != 0u;
    pixel_input.ps_pos_y =
        (active_pixel_inputs & UINT32_C(0x00000200)) != 0u;
    pixel_input.ps_pos_xy =
        pixel_input.ps_pos_x && pixel_input.ps_pos_y;
    pixel_input.ps_pos_z =
        (active_pixel_inputs & UINT32_C(0x00000400)) != 0u;
    pixel_input.ps_pos_w =
        (active_pixel_inputs & UINT32_C(0x00000800)) != 0u;
    pixel_input.ps_front_face =
        (active_pixel_inputs & UINT32_C(0x00001000)) != 0u;
    pixel_input.ps_sample_shading =
        (active_pixel_inputs & UINT32_C(0x00000011)) != 0u;
    pixel_input.ps_no_perspective =
        (active_pixel_inputs & UINT32_C(0x00000020)) != 0u;
    pixel_input.ps_pixel_kill_enable =
        request.pixel_kill_enable;
    pixel_input.ps_depth_export_enable =
        request.pixel_depth_export_enable;
    pixel_input.ps_sample_mask_export_enable =
        request.pixel_sample_mask_export_enable;
    pixel_input.ps_early_z = request.pixel_early_z;
    pixel_input.ps_execute_on_noop =
        request.pixel_execute_on_noop;
    pixel_input.mrt_output_mask =
        request.pixel_mrt_output_mask;
    pixel_input.dual_source_blending =
        request.stage == Gen5ShaderStage::Pixel &&
        request.pixel_dual_source_blending;
    pixel_input.alpha_blend_source = static_cast<ShaderAlphaBlendSource>(request.pixel_alpha_blend_source);
    for (std::size_t index = 0;
         index < request.pixel_target_output_mode.size(); ++index) {
        pixel_input.target_output_mode[index] =
            request.pixel_target_output_mode[index];
        pixel_input.target_export_mapping[index].packed =
            request.pixel_target_export_mapping[index];
    }
    const auto system_inputs =
        request.pixel_input_address & UINT32_C(0x000000ff);
    pixel_input.ps_system_input_base =
        std::popcount(system_inputs & UINT32_C(0x00000001)) * 2u +
        std::popcount(system_inputs & UINT32_C(0x00000002)) * 2u +
        std::popcount(system_inputs & UINT32_C(0x00000004)) * 2u +
        std::popcount(system_inputs & UINT32_C(0x00000008)) * 3u +
        std::popcount(system_inputs & UINT32_C(0x00000010)) * 2u +
        std::popcount(system_inputs & UINT32_C(0x00000020)) * 2u +
        std::popcount(system_inputs & UINT32_C(0x00000040)) * 2u +
        std::popcount(system_inputs & UINT32_C(0x00000080));

    ShaderRecompiler::CompileOptions options{};
    options.stage =
        request.stage == Gen5ShaderStage::Vertex
        ? ShaderType::Vertex
        : request.stage == Gen5ShaderStage::Pixel
            ? ShaderType::Pixel
            : ShaderType::Compute;
    options.lane_mask_mode = ShaderLaneMaskMode::PerInvocation;
    options.wave_size = request.wave_size;
    options.shader_trap_enabled = request.shader_trap_enabled;
    options.user_data_base = request.user_data_base;
    options.user_data_count = std::min<std::uint32_t>(
        request.user_data_count,
        static_cast<std::uint32_t>(request.user_data.size()));
    options.descriptor_set = request.descriptor_set;



    if (request.stage != Gen5ShaderStage::Compute) {
        options.push_constant_offset = 128u;
    }
    options.shader_hash = request.shader_address;
    options.shader_base = request.shader_address;
    options.dump_ir = false;
    options.user_data = request.user_data.data();
    options.read_memory = request.read_memory;
    options.read_memory_data = request.read_memory_context;
    options.compute_input_info =
        request.stage == Gen5ShaderStage::Compute ? &input : nullptr;
    options.vertex_input_info =
        request.stage == Gen5ShaderStage::Vertex
        ? &vertex_input : nullptr;
    options.pixel_input_info =
        request.stage == Gen5ShaderStage::Pixel
        ? &pixel_input : nullptr;

    ShaderRecompiler::CompileResult result{};
    std::uint32_t compute_lds_bytes{};
#if defined(LSX4_PS5_DESKTOP_PATH)
    Gen5ShaderReuseCache::BorrowedProgram borrowed_program;
    bool optimized_spirv{};
#endif
    const bool reused_compilation = gen5_shader_reuse.Find(request, result, compute_lds_bytes
#if defined(LSX4_PS5_DESKTOP_PATH)
        , borrowed_program, &optimized_spirv
#endif
        );
    if (!reused_compilation) {
        if (gen5_rejected_compiles.Find(request, error)) return false;
        Gen5RejectedCompileMemo::Recorder recorder{request.read_memory, request.read_memory_context};
        if (request.read_memory != nullptr) {
            options.read_memory = &Gen5RejectedCompileMemo::Recorder::Record;
            options.read_memory_data = &recorder;
        }
        if (!ShaderRecompiler::TryRecompile(request.code, options, result, &error)) {
            gen5_rejected_compiles.Insert(request, recorder, result.runtime_inputs_reached, error);
            return false;
        }
        options.read_memory = request.read_memory;
        options.read_memory_data = request.read_memory_context;
    }
    if (!reused_compilation && PreserveGen5ParallelBufferLoads(result.program) != 0u &&
        !ShaderRecompiler::Spirv::EmitProgram(
            result.program, result.resources, options.vertex_input_info,
            options.pixel_input_info, options.compute_input_info, result.spirv, &error)) {
        return false;
    }
    if (!reused_compilation && request.stage == Gen5ShaderStage::Compute &&
        !ConfigureGen5ComputeLds(result.spirv, request.compute_lds_dwords, compute_lds_bytes, error)) {
        return false;
    }
    if (!reused_compilation && !NormalizeGen5SharedLoopContinues(result.spirv, error)) {
        if (request.rejected_loop_spirv != nullptr && result.spirv.size() <= 1048576u) {
            *request.rejected_loop_spirv = std::move(result.spirv);
        }
        return false;
    }
#if defined(LSX4_PS5_DESKTOP_PATH)
    if (!reused_compilation) {
        const auto original_words = result.spirv.size();
        optimized_spirv = OptimizeGen5CompileArtifact(request, result.spirv);
#if defined(__ANDROID__)
        if (request.optimize_spirv) {
            static std::atomic<unsigned> optimization_logs{};
            if (optimization_logs.fetch_add(1u, std::memory_order_relaxed) < 32u) {
                __android_log_print(ANDROID_LOG_INFO, "LSX4-PS5-GFX",
                    "compile-artifact stage=%u shader=0x%llx optimized=%u words=%zu->%zu",
                    unsigned(request.stage), static_cast<unsigned long long>(request.shader_address),
                    optimized_spirv ? 1u : 0u, original_words, result.spirv.size());
            }
        }
#else
        (void)original_words;
#endif
        std::size_t certified_code_words{};
        if (request.certified_vertex_program_identity && request.stage == Gen5ShaderStage::Vertex) {
            namespace Decoder = ShaderRecompiler::Decoder;
            Decoder::Program decoded;


            if (Decoder::DecodeProgram(request.code, decoded, nullptr))
                certified_code_words = Gen5DecodedShaderFootprint(request.code.size(),
                    std::span<const Decoder::Instruction>{decoded.instructions},
                    [](const auto& i) { return i.opcode == Decoder::Opcode::SSetpcB64; },
                    [](const auto& i) { return i.opcode >= Decoder::Opcode::SBranch &&
                        i.opcode <= Decoder::Opcode::SCbranchExecnz; },
                    [](const auto& i) { return i.opcode == Decoder::Opcode::SEndpgm; });
#if defined(__ANDROID__)
            static std::atomic<unsigned> certificate_reports{};
            if (certificate_reports.fetch_add(1u, std::memory_order_relaxed) < 16u)
                __android_log_print(ANDROID_LOG_INFO, "LSX4-PS5-AUDIT",
                    "vertex-certificate shader=%llx compiled_words=%zu window_words=%zu fallback_full=%u",
                    static_cast<unsigned long long>(request.shader_address), certified_code_words,
                    request.code.size(), certified_code_words ? 0u : 1u);
#endif
        }
        gen5_shader_reuse.Insert(request, result, compute_lds_bytes, optimized_spirv, certified_code_words);
    }
#else
    if (!reused_compilation) gen5_shader_reuse.Insert(request, result, compute_lds_bytes);
#endif
#if defined(LSX4_PS5_DESKTOP_PATH) && defined(__ANDROID__)
    if (!reused_compilation) AuditColdShader(request, result.spirv);
#endif
#if defined(LSX4_PS5_DESKTOP_PATH)
    if (request.immutable_spirv_output && *request.immutable_spirv_output)
        spirv.clear();
    else
#endif
    spirv = std::move(result.spirv);
#if defined(LSX4_PS5_DESKTOP_PATH)
    const auto& resolved_program = borrowed_program ? borrowed_program.Get() : result.program;
#define LSX4_GEN5_BINDING_PROGRAM resolved_program
#else

#define LSX4_GEN5_BINDING_PROGRAM result.program
#endif
    if (program_info != nullptr) {
        *program_info = {};
        program_info->reused_compilation = reused_compilation;
#if defined(LSX4_PS5_DESKTOP_PATH)
        program_info->optimized_spirv = optimized_spirv;
#endif
        program_info->compute_lds_bytes = compute_lds_bytes;
        program_info->vertex_fetch = request.vertex_fetch;
        program_info->dual_source_blending =
            pixel_input.dual_source_blending;
        program_info->alpha_blend_source = request.pixel_alpha_blend_source;
        program_info->descriptor_set =
            LSX4_GEN5_BINDING_PROGRAM.bindings.descriptor_set;
        program_info->push_constant_offset =
            LSX4_GEN5_BINDING_PROGRAM.bindings.push_constant_offset;
        program_info->push_constant_size =
            LSX4_GEN5_BINDING_PROGRAM.bindings.push_constant_size;
        std::array<std::uint32_t, 32> active_pixel_inputs{};
        std::size_t active_pixel_count = 0u;
        for (const auto& input_binding : LSX4_GEN5_BINDING_PROGRAM.info.inputs) {
            if (input_binding.kind == ShaderRecompiler::IR::StageInputKind::Parameter) {
                if (active_pixel_count >= active_pixel_inputs.size() || input_binding.location >= 32u) {
                    error = "invalid shader parameter interface";
                    return false;
                }
                active_pixel_inputs[active_pixel_count++] = input_binding.location;
            }
        }
        for (const auto& input_binding :
             LSX4_GEN5_BINDING_PROGRAM.info.inputs) {
            if (input_binding.kind ==
                    ShaderRecompiler::IR::StageInputKind::Parameter &&
                input_binding.location < 32u) {
                const auto mapped_location =
                    request.stage == Gen5ShaderStage::Pixel
                    ? ResolvePixelParameterLocation(
                          request.pixel_interpolator_settings, request.pixel_input_count,
                          std::span<const std::uint32_t>{active_pixel_inputs.data(), active_pixel_count},
                          input_binding.location)
                    : input_binding.location;
                if (mapped_location >= 32u) {
                    error = "unrepresentable shader parameter interface";
                    return false;
                }
                program_info->parameter_input_mask |=
                    1u << mapped_location;
                if (input_binding.per_vertex)
                    program_info->per_vertex_input_mask |= 1u << mapped_location;
            } else if (
                input_binding.kind ==
                ShaderRecompiler::IR::StageInputKind::FragCoord) {
                program_info->uses_fragment_coordinates = true;
            }
        }
        for (const auto& output_binding :
             LSX4_GEN5_BINDING_PROGRAM.info.outputs) {
            if (output_binding.kind ==
                    ShaderRecompiler::IR::StageOutputKind::Parameter &&
                output_binding.location < 32u) {
                program_info->parameter_output_mask |=
                    1u << output_binding.location;
            } else if (
                output_binding.kind ==
                    ShaderRecompiler::IR::StageOutputKind::Mrt &&
                output_binding.index < 32u) {
                program_info->mrt_output_mask |=
                    1u << output_binding.index;
            }
        }
        program_info->flattened_srt =
            result.resources.flattened_srt;
        for (const auto reg :
             LSX4_GEN5_BINDING_PROGRAM.bindings.user_data_registers) {
            const auto index =
                reg - LSX4_GEN5_BINDING_PROGRAM.user_data_base;
            program_info->packed_user_data_indices.push_back(
                index);
            program_info->packed_user_data.push_back(
                index < result.resources.user_data.size()
                    ? result.resources.user_data[index] : 0u);
        }

        if (!CompleteGen5PushConstantRows(program_info->push_constant_size,
                                          program_info->packed_user_data)) {
            error = "invalid emitted user-data push block";
            return false;
        }
        for (const auto& descriptor :
             LSX4_GEN5_BINDING_PROGRAM.bindings.descriptors) {
            Gen5DescriptorBinding binding{};
            binding.kind =
                static_cast<std::uint32_t>(descriptor.kind);
            binding.binding = descriptor.binding;
            binding.resources = descriptor.resources;
            program_info->descriptors.push_back(
                std::move(binding));
        }
        program_info->address_count =
            LSX4_GEN5_BINDING_PROGRAM.info.addresses.size();
        for (std::size_t index = 0;
             index < LSX4_GEN5_BINDING_PROGRAM.info.buffers.size(); ++index) {
            const auto& descriptor = result.resources.buffers[index];
            const auto& resource = LSX4_GEN5_BINDING_PROGRAM.info.buffers[index];
            Gen5BufferBinding binding{};
            binding.descriptor = descriptor.dwords;
            binding.descriptor_dword_count =
                descriptor.dword_count;
            binding.guest_address =
                static_cast<std::uint64_t>(descriptor.dwords[0]) |
                (static_cast<std::uint64_t>(
                     descriptor.dwords[1] & UINT32_C(0xffff)) << 32u);
            const auto stride =
                (descriptor.dwords[1] >> 16u) & UINT32_C(0x3fff);
            binding.byte_count =
                static_cast<std::uint64_t>(descriptor.dwords[2]) *
                std::max(stride, 1u);
            binding.byte_count = std::max<std::uint64_t>(
                binding.byte_count, resource.max_byte_extent);
            if (resource.bvh) {
                ShaderRecompiler::BvhDescriptorRange range;
                if (!ShaderRecompiler::DecodeBoundedBvhDescriptor(
                        descriptor.dwords, descriptor.dword_count, range)) {
                    error = "BVH descriptor no longer fits leased buffer";
                    return false;
                }
                binding.guest_address = range.address;
                binding.byte_count = range.bytes;
            }
            binding.read = resource.read;
            binding.written = resource.written;
            binding.atomic = resource.atomic;
            for (std::uint32_t offset = 0;
                 offset + descriptor.dword_count <=
                     options.user_data_count;
                 ++offset) {
                if (std::equal(
                        descriptor.dwords.begin(),
                        descriptor.dwords.begin() +
                            descriptor.dword_count,
                        request.user_data.begin() + offset)) {
                    binding.user_data_dword = offset;
                    break;
                }
            }
            program_info->buffers.push_back(binding);
        }
        for (std::size_t index = 0;
             index < LSX4_GEN5_BINDING_PROGRAM.info.images.size(); ++index) {
            const auto& descriptor = result.resources.images[index];
            const auto& resource = LSX4_GEN5_BINDING_PROGRAM.info.images[index];
            Gen5ImageBinding binding{};
            binding.descriptor = descriptor.dwords;
            binding.descriptor_dword_count =
                descriptor.dword_count;
            binding.guest_address =
                ((static_cast<std::uint64_t>(descriptor.dwords[0]) |
                  (static_cast<std::uint64_t>(
                       descriptor.dwords[1] & UINT32_C(0xff)) << 32u))
                 << 8u);
            binding.width =
                (((descriptor.dwords[1] >> 30u) & 3u) |
                 ((descriptor.dwords[2] & UINT32_C(0x3fff)) << 2u)) +
                1u;
            binding.height =
                ((descriptor.dwords[2] >> 14u) &
                 UINT32_C(0x3fff)) + 1u;
            binding.depth =
                (descriptor.dwords[4] & UINT32_C(0x1fff)) + 1u;
            binding.type =
                (descriptor.dwords[3] >> 28u) & UINT32_C(0xf);
            binding.format =
                (descriptor.dwords[1] >> 20u) & UINT32_C(0x1ff);
            binding.tile_mode =
                (descriptor.dwords[3] >> 20u) & UINT32_C(0x1f);
            binding.read = resource.read;
            binding.written = resource.written;
            binding.atomic = resource.atomic;
            binding.resource_kind =
                static_cast<std::uint32_t>(resource.kind);
            binding.depth_compare = resource.depth_compare;
            program_info->images.push_back(binding);
        }
        for (std::size_t index = 0; index < result.resources.samplers.size(); ++index) {
            const auto& descriptor = result.resources.samplers[index];
            Gen5SamplerBinding binding{};
            binding.descriptor = descriptor.dwords;
            binding.descriptor_dword_count =
                descriptor.dword_count;
            binding.depth_compare = LSX4_GEN5_BINDING_PROGRAM.info.samplers[index].depth_compare;
            program_info->samplers.push_back(binding);
        }
        for (std::size_t index = 0;
             index < LSX4_GEN5_BINDING_PROGRAM.info.addresses.size();
             ++index) {
            const auto& resource =
                LSX4_GEN5_BINDING_PROGRAM.info.addresses[index];
            const auto& snapshot =
                result.resources.addresses[index];
            program_info->addresses.push_back({
                .guest_base = snapshot.guest_base,
                .binding_base = snapshot.binding_base,
                .min_offset = resource.min_offset,
                .read = resource.read,
                .written = resource.written,
                .atomic = resource.atomic});
        }
        if (program_info->buffers.size() == 2u &&
            program_info->images.empty() &&
            program_info->address_count == 0u) {
            const Gen5BufferBinding* source{};
            const Gen5BufferBinding* destination{};
            for (const auto& buffer : program_info->buffers) {
                if (buffer.read && !buffer.written &&
                    !buffer.atomic) {
                    source = &buffer;
                } else if (buffer.written && !buffer.atomic) {
                    destination = &buffer;
                }
            }
            if (source != nullptr && destination != nullptr &&
                source != destination &&
                source->user_data_dword != UINT32_MAX &&
                destination->user_data_dword != UINT32_MAX) {
                program_info->simple_buffer_copy = true;
                program_info->copy_source_user_data =
                    source->user_data_dword;
                program_info->copy_destination_user_data =
                    destination->user_data_dword;
            }
        }
        if (program_info->buffers.empty() &&
            program_info->images.size() == 2u &&
            program_info->address_count == 0u) {
            const Gen5ImageBinding* source{};
            const Gen5ImageBinding* destination{};
            std::uint32_t source_index{};
            std::uint32_t destination_index{};
            for (std::uint32_t index = 0;
                 index < program_info->images.size(); ++index) {
                const auto& image = program_info->images[index];
                if (image.read && !image.written && !image.atomic) {
                    source = &image;
                    source_index = index;
                } else if (image.written && !image.atomic) {
                    destination = &image;
                    destination_index = index;
                }
            }
            if (source != nullptr && destination != nullptr &&
                source != destination &&
                source->guest_address != 0 &&
                destination->guest_address != 0 &&
                source->guest_address != destination->guest_address &&
                source->width == destination->width &&
                source->height == destination->height &&
                source->format == destination->format &&
                source->tile_mode == destination->tile_mode) {
                program_info->simple_image_copy = true;
                program_info->copy_source_image = source_index;
                program_info->copy_destination_image =
                    destination_index;
            }
        }
    }
#undef LSX4_GEN5_BINDING_PROGRAM
#if defined(LSX4_PS5_DESKTOP_PATH)
    if (request.immutable_spirv_output && *request.immutable_spirv_output)
        return !(*request.immutable_spirv_output)->empty();
#endif
    return !spirv.empty();
}

}
