// SPDX-License-Identifier: MIT

#include "dynamic_translation/hle_thunk_identity.h"
#include "fex_context_bridge_api.h"

#include <algorithm>
#include <cerrno>
#include <cinttypes>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>

#include <dlfcn.h>
#include <sys/mman.h>
#include <unistd.h>
#include <signal.h>

namespace {
Lsx4Fex2608RuntimeBridgeApiV2* signal_api;
void* signal_runtime;
void HandleSignal(int signo, siginfo_t* info, void* context) {
  if (signal_api && signal_runtime && signal_api->handle_host_signal(signal_runtime, signo, info, context)
      == LSX4_FEX2608_HOST_SIGNAL_HANDLED) return;
  const char message[] = "L65 smoke: unhandled host signal\n";
  write(2, message, sizeof(message)-1);
  _exit(128+signo);
}
std::uint8_t* dirty_table;
std::uint8_t* test_data;
constexpr std::size_t test_bytes = 32 * 4096;


constexpr std::uint64_t kGuestExitSyscall = UINT64_C(0x5ad00002);
constexpr std::uint64_t kExpectedExit = UINT64_C(0x2608f3e5);
constexpr std::uint64_t kRequestCookie = UINT64_C(0x53544147454a4954);
constexpr std::uint64_t kGuestThread = UINT64_C(0x26080001);

[[noreturn]] void Fail(const char* stage, std::int64_t value = 0) {
  const int saved_errno = errno;
  std::fprintf(stderr,
               "FEX2608_STAGED_JIT_SMOKE FAIL stage=%s value=%" PRId64
               " errno=%d (%s)\n",
               stage, value, saved_errno, std::strerror(saved_errno));
  std::fflush(stderr);
  std::exit(1);
}

void Require(bool condition, const char* stage, std::int64_t value = 0) {
  if (!condition) {
    Fail(stage, value);
  }
}

std::uint32_t CacheLineSize(int name) {
  const long value = sysconf(name);
  return value > 0 && static_cast<unsigned long>(value) <= UINT32_MAX
             ? static_cast<std::uint32_t>(value)
             : UINT32_C(64);
}

std::int32_t RejectUnexpectedHle(void*, const Lsx4FexHleCallFrameV3*,
                                 Lsx4FexHleResultFrameV3*) {
  return LSX4_FEX_STATUS_UNSUPPORTED;
}

void ReportFatal(void*, std::int32_t status, const char* message) {
  std::fprintf(stderr,
               "FEX2608_STAGED_JIT_SMOKE BRIDGE_FATAL status=%d message=%s\n",
               status, message != nullptr ? message : "-");
}

void EmitGuestProgram(void* mapping, std::size_t mapping_size) {
  auto* code = static_cast<std::uint8_t*>(mapping);
  std::memset(code, 0xcc, mapping_size);
  std::size_t cursor = 0;

  auto byte = [&](unsigned value) { code[cursor++] = value; };
  auto imm64 = [&](std::uint64_t value) { std::memcpy(code + cursor, &value, 8); cursor += 8; };
  auto dest = [&](unsigned page, unsigned offset) {
    byte(0x48); byte(0xbf); imm64(reinterpret_cast<std::uint64_t>(test_data + page * 4096 + offset));
  };


  for (unsigned i = 0; i != 6; ++i) {
    const unsigned width = 1U << i;
    dest(i * 3, 4096 - (width == 1 ? 1 : width - 1));
    byte(0x48); byte(0xb8); imm64(0x1716151413121110ULL);


    byte(0x48); byte(0x39); byte(0x07);
    if (width == 1) { byte(0x88); byte(0x07); }
    if (width == 2) { byte(0x66); byte(0x89); byte(0x07); }
    if (width == 4) { byte(0x89); byte(0x07); }
    if (width == 8) { byte(0x48); byte(0x89); byte(0x07); }
    if (width == 16) {
      byte(0x66); byte(0x48); byte(0x0f); byte(0x6e); byte(0xc0);
      byte(0xf3); byte(0x0f); byte(0x7f); byte(0x07);
    }
    if (width == 32) {
      byte(0xc5); byte(0xfd); byte(0xef); byte(0xc0);
      byte(0xc5); byte(0xfe); byte(0x7f); byte(0x07);
    }
    byte(0x75); byte(0x02); byte(0x0f); byte(0x0b);
  }
  dest(18, 4090);
  byte(0xb9); byte(32); byte(0); byte(0); byte(0);
  byte(0xb0); byte(0xa7); byte(0xfc); byte(0xf3); byte(0xaa);
  byte(0x48); byte(0xbc); imm64(reinterpret_cast<std::uint64_t>(test_data + 22 * 4096 + 4));
  byte(0x50); byte(0x58);
  byte(0x48); byte(0xbc); imm64(reinterpret_cast<std::uint64_t>(test_data + 26 * 4096 + 8));
  byte(0x50); byte(0x51); byte(0x59); byte(0x58);
  dest(29, 4);
  byte(0xb9); byte(16); byte(0); byte(0); byte(0);
  byte(0xb0); byte(0xb6); byte(0xfd); byte(0xf3); byte(0xaa); byte(0xfc);



  byte(0x48); byte(0xb8); imm64(reinterpret_cast<std::uint64_t>(test_data + 4096));
  byte(0x48); byte(0x87); byte(0x00);
  byte(0x48); byte(0xb8); imm64(reinterpret_cast<std::uint64_t>(test_data + 8192));
  byte(0xf0); byte(0x48); byte(0x0f); byte(0xc1); byte(0x00);
  byte(0x48); byte(0xba); imm64(reinterpret_cast<std::uint64_t>(test_data + 5 * 4096));
  byte(0x31); byte(0xc0);
  byte(0xbb); byte(1); byte(0); byte(0); byte(0);
  byte(0xb9); byte(2); byte(0); byte(0); byte(0);
  byte(0xf0); byte(0x48); byte(0x0f); byte(0xc7); byte(0x0a);
  byte(0x75); byte(0x02); byte(0x0f); byte(0x0b);

  code[cursor++] = UINT8_C(0x48);
  code[cursor++] = UINT8_C(0xbf);
  std::memcpy(code + cursor, &kExpectedExit, sizeof(kExpectedExit));
  cursor += sizeof(kExpectedExit);

  code[cursor++] = UINT8_C(0xb8);
  const std::uint32_t syscall = static_cast<std::uint32_t>(kGuestExitSyscall);
  std::memcpy(code + cursor, &syscall, sizeof(syscall));
  cursor += sizeof(syscall);

  code[cursor++] = UINT8_C(0x0f);
  code[cursor++] = UINT8_C(0x05);
  code[cursor++] = UINT8_C(0xf4);

  __builtin___clear_cache(static_cast<char*>(mapping),
                          static_cast<char*>(mapping) + cursor);
}

}

int main(int argc, char** argv) {
  Require(argc == 2, "usage-context-bridge-path", argc);

  void* bridge_handle = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
  if (bridge_handle == nullptr) {
    const char* message = dlerror();
    std::fprintf(stderr, "FEX2608_STAGED_JIT_SMOKE dlerror=%s\n",
                 message != nullptr ? message : "-");
    Fail("dlopen-context-bridge");
  }
  dlerror();
  auto get_api = reinterpret_cast<Lsx4Fex2608GetRuntimeBridgeApiFnV2>(
      dlsym(bridge_handle, LSX4_FEX2608_GET_RUNTIME_BRIDGE_API_V2_SYMBOL));
  const char* symbol_error = dlerror();
  Require(get_api != nullptr && symbol_error == nullptr, "dlsym-runtime-api");
  auto query_proof_metrics =
      reinterpret_cast<Lsx4Fex2608ProofMetricsQueryFnV1>(
          dlsym(bridge_handle,
                LSX4_FEX2608_PROOF_METRICS_QUERY_V1_SYMBOL));
  Require(query_proof_metrics != nullptr, "dlsym-proof-metrics-query");

  Lsx4Fex2608RuntimeBridgeApiV2 api{};
  Require(get_api(LSX4_FEX2608_RUNTIME_BRIDGE_ABI_V2, sizeof(api), &api) ==
              LSX4_FEX_STATUS_OK,
          "get-runtime-api");
  Require(api.struct_size >= sizeof(api) &&
              api.abi_version == LSX4_FEX2608_RUNTIME_BRIDGE_ABI_V2 &&
              api.create_runtime != nullptr && api.run_mapped_entry != nullptr &&
              api.bind_host_thread != nullptr &&
              api.unbind_host_thread != nullptr &&
              api.classify_signal_context_pc != nullptr &&
              api.classify_signal_context_pc(nullptr, nullptr) == 0 &&
              api.decode_signal_context_guest_rip != nullptr &&
              api.decode_signal_context_guest_rip(nullptr, nullptr) == 0,
          "runtime-api-contract");

  constexpr uint32_t kLegacyRuntimeApiSize =
      offsetof(Lsx4Fex2608RuntimeBridgeApiV2,
               decode_signal_context_guest_rip);
  Lsx4Fex2608RuntimeBridgeApiV2 legacy_api{};
  Require(get_api(LSX4_FEX2608_RUNTIME_BRIDGE_ABI_V2,
                  kLegacyRuntimeApiSize, &legacy_api) ==
                  LSX4_FEX_STATUS_OK &&
              legacy_api.struct_size >= kLegacyRuntimeApiSize &&
              legacy_api.release_guest_thread != nullptr &&
              legacy_api.decode_signal_context_guest_rip == nullptr,
          "runtime-api-optional-tail");

  const long detected_page_size = sysconf(_SC_PAGESIZE);
  Require(detected_page_size > 0 &&
              static_cast<unsigned long>(detected_page_size) <= UINT32_MAX,
          "page-size", detected_page_size);
  const auto page_size = static_cast<std::size_t>(detected_page_size);
  const std::size_t stack_size = std::max<std::size_t>(UINT64_C(64) * 1024,
                                                       page_size * 4);

  void* code = mmap(nullptr, page_size, PROT_READ | PROT_WRITE,
                    MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
  Require(code != MAP_FAILED, "code-mmap");
  void* stack = mmap(nullptr, stack_size, PROT_READ | PROT_WRITE,
                     MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
  Require(stack != MAP_FAILED, "stack-mmap");
  test_data = static_cast<std::uint8_t*>(mmap(nullptr, test_bytes, PROT_READ | PROT_WRITE,
      MAP_PRIVATE | MAP_ANONYMOUS, -1, 0));
  Require(test_data != MAP_FAILED, "test-data-map");
  dirty_table = static_cast<std::uint8_t*>(mmap(nullptr, std::size_t{1} << 33,
      PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0));
  Require(dirty_table != MAP_FAILED, "dirty-table-map");
  using Configure = std::int32_t (*)(std::uint8_t*, std::uint32_t, std::uint32_t) noexcept;
  auto configure = reinterpret_cast<Configure>(dlsym(bridge_handle, "lsx4_fex2608_dirty_pages_configure_v3"));
  Require(configure != nullptr, "v3-symbol");
  Require(configure(dirty_table, 3, 31) != 0, "reject-bad-count");
  Require(configure(dirty_table, 7, 32) != 0, "reject-stack-skip");
  Require(configure(nullptr, 3, 32) != 0, "reject-null");
  Require(configure(dirty_table, 3, 32) == 0, "configure-v3");
  Require(configure(dirty_table, 3, 32) != 0, "reject-live-reconfigure");
  EmitGuestProgram(code, page_size);
  Require(mprotect(code, page_size, PROT_READ | PROT_EXEC) == 0,
          "code-mprotect-rx");

  Lsx4FexExecutableRangeV5 executable_range{};
  executable_range.address = reinterpret_cast<std::uint64_t>(code);
  executable_range.size = page_size;
  executable_range.range_cookie = UINT64_C(0x5354414745434f44);
  executable_range.protection = PROT_READ | PROT_EXEC;
  executable_range.range_flags = LSX4_FEX_RANGE_EXECUTABLE;

  Lsx4FexExecutableRangeSnapshotV5 range_snapshot{};
  range_snapshot.struct_size = sizeof(range_snapshot);
  range_snapshot.abi_version = LSX4_FEX_EXECUTABLE_RANGE_ABI_V5;
  range_snapshot.generation = 1;
  range_snapshot.ranges = &executable_range;
  range_snapshot.capacity = 1;
  range_snapshot.range_count = 1;

  Lsx4FexHostCallbacksV3 callbacks{};
  callbacks.struct_size = sizeof(callbacks);
  callbacks.abi_version = LSX4_FEX_BACKEND_ABI_V3;
  callbacks.dispatch_hle = RejectUnexpectedHle;
  callbacks.fatal_error = ReportFatal;
  callbacks.acquire_guest_memory_lease = [](void*, std::uint64_t address, std::uint64_t size,
      std::uint32_t access, std::uint64_t* token) -> std::int32_t {
    if (!token) return LSX4_FEX_STATUS_INVALID_ARGUMENT;
    *token = 0;
    const auto begin = reinterpret_cast<std::uintptr_t>(test_data);
    constexpr unsigned perms = LSX4_FEX_GUEST_MEMORY_ACCESS_READ | LSX4_FEX_GUEST_MEMORY_ACCESS_WRITE;
    if (address < begin || address >= begin + test_bytes || !size || size > begin + test_bytes - address ||
        !(access & perms) || (access & ~(perms | LSX4_FEX_GUEST_MEMORY_ACCESS_NO_HOST_REENTRY)))
      return LSX4_FEX_STATUS_INVALID_ARGUMENT;
    *token = 1;
    return LSX4_FEX_STATUS_OK;
  };
  callbacks.release_guest_memory_lease = [](void*, std::uint64_t) {};

  Lsx4Fex2608RuntimeCreateRequestV2 create_request{};
  create_request.struct_size = sizeof(create_request);
  create_request.abi_version = LSX4_FEX2608_RUNTIME_BRIDGE_ABI_V2;
  create_request.host_features.struct_size =
      sizeof(create_request.host_features);
  create_request.host_features.abi_version = LSX4_FEX2608_CONTEXT_BRIDGE_ABI;
  create_request.host_features.feature_mask = 0;
  create_request.host_features.dcache_line_size =
      CacheLineSize(_SC_LEVEL1_DCACHE_LINESIZE);
  create_request.host_features.icache_line_size =
      CacheLineSize(_SC_LEVEL1_ICACHE_LINESIZE);
  create_request.host_features.page_size =
      static_cast<std::uint32_t>(page_size);
  create_request.strong_memory_mode =
      LSX4_FEX2608_STRONG_MEMORY_SOFTWARE_TSO;
  create_request.create_flags =
      LSX4_FEX2608_CREATE_FULL_HOST_SIGNAL_OWNER;
  create_request.host_callbacks = &callbacks;
  create_request.hle_thunk_identity =
      Lsx4::Translation::FexThunkIdentity.data();
  create_request.hle_thunk_identity_size = static_cast<std::uint32_t>(
      Lsx4::Translation::FexThunkIdentity.size());
  create_request.initial_executable_ranges = &range_snapshot;
  create_request.request_cookie = kRequestCookie;

  Lsx4Fex2608RuntimeCreateResultV2 create_result{};
  create_result.struct_size = sizeof(create_result);
  create_result.abi_version = LSX4_FEX2608_RUNTIME_BRIDGE_ABI_V2;
  const std::int32_t create_status =
      api.create_runtime(&create_request, &create_result);
  if (create_status != LSX4_FEX_STATUS_OK ||
      create_result.status != LSX4_FEX_STATUS_OK ||
      create_result.runtime == nullptr ||
      create_result.request_cookie != kRequestCookie) {
    std::fprintf(stderr,
                 "FEX2608_STAGED_JIT_SMOKE create status=%d result=%d "
                 "features=0x%" PRIx64 " diagnostics=0x%" PRIx64
                 " message=%s\n",
                 create_status, create_result.status,
                 create_result.runtime_features, create_result.diagnostics,
                 create_result.error_message != nullptr
                     ? create_result.error_message
                     : "-");
    Fail("create-staged-runtime", create_status);
  }

  signal_api = &api;
  signal_runtime = create_result.runtime;
  struct sigaction action{};
  action.sa_sigaction = HandleSignal;
  sigemptyset(&action.sa_mask);
  action.sa_flags = SA_SIGINFO | SA_NODEFER;
  Require(sigaction(SIGBUS, &action, nullptr) == 0, "sigbus-owner");
  Require(sigaction(SIGSEGV, &action, nullptr) == 0, "sigsegv-owner");
  Require(sigaction(SIGILL, &action, nullptr) == 0, "sigill-owner");
  Require(sigaction(SIGTRAP, &action, nullptr) == 0, "sigtrap-owner");
  Require(sigaction(SIGURG, &action, nullptr) == 0, "sigurg-owner");
  Lsx4FexThreadIdentityV3 identity{};
  identity.struct_size = sizeof(identity);
  identity.abi_version = LSX4_FEX_BACKEND_ABI_V3;
  identity.guest_thread = kGuestThread;
  Require(api.bind_host_thread(create_result.runtime, &identity) ==
              LSX4_FEX_STATUS_OK,
          "bind-host-thread");

  Lsx4FexMappedSegmentV5 segments[3]{};
  segments[0].address = reinterpret_cast<std::uint64_t>(code);
  segments[0].size = page_size;
  segments[0].range_cookie = executable_range.range_cookie;
  segments[0].protection = PROT_READ | PROT_EXEC;
  segments[0].range_flags = LSX4_FEX_RANGE_EXECUTABLE;
  segments[1].address = reinterpret_cast<std::uint64_t>(stack);
  segments[1].size = stack_size;
  segments[1].range_cookie = UINT64_C(0x535441474553544b);
  segments[1].protection = PROT_READ | PROT_WRITE;

  segments[2].address = reinterpret_cast<std::uint64_t>(test_data);
  segments[2].size = test_bytes;
  segments[2].range_cookie = 0x6544415441ULL;
  segments[2].protection = PROT_READ | PROT_WRITE;
  Lsx4FexMappedEntryRequestV5 mapped_entry{};
  mapped_entry.struct_size = sizeof(mapped_entry);
  mapped_entry.abi_version = LSX4_FEX_MAPPED_ENTRY_ABI_V5;
  mapped_entry.entry = reinterpret_cast<std::uint64_t>(code);
  mapped_entry.stack_base = reinterpret_cast<std::uint64_t>(stack);
  mapped_entry.stack_size = stack_size;
  mapped_entry.tls_module_id = 1;
  mapped_entry.tcb_base = reinterpret_cast<std::uint64_t>(stack) + 0x100;
  mapped_entry.segments = segments;
  mapped_entry.segment_count = 3;
  mapped_entry.executable_ranges = &range_snapshot;
  mapped_entry.request_cookie = kRequestCookie;

  Lsx4Fex2608RunMappedEntryRequestV2 run_request{};
  run_request.struct_size = sizeof(run_request);
  run_request.abi_version = LSX4_FEX2608_RUNTIME_BRIDGE_ABI_V2;
  run_request.mapped_entry = &mapped_entry;

  Lsx4Fex2608RunMappedEntryResultV2 run_result{};
  run_result.struct_size = sizeof(run_result);
  run_result.abi_version = LSX4_FEX2608_RUNTIME_BRIDGE_ABI_V2;
  const std::int32_t run_status = api.run_mapped_entry(
      create_result.runtime, &run_request, &run_result);
  const std::int32_t unbind_status =
      api.unbind_host_thread(create_result.runtime);

  if (run_status != LSX4_FEX_STATUS_OK ||
      run_result.mapped_entry.status != LSX4_FEX_STATUS_OK ||
      run_result.mapped_entry.request_cookie != kRequestCookie ||
      run_result.mapped_entry.guest_exit_code != kExpectedExit ||
      run_result.final_context.guest_thread != kGuestThread) {
    std::fprintf(stderr,
                 "FEX2608_STAGED_JIT_SMOKE run status=%d result=%d "
                 "exit=0x%" PRIx64 " expected=0x%" PRIx64
                 " rip=0x%" PRIx64 " thread=0x%" PRIx64 "\n",
                 run_status, run_result.mapped_entry.status,
                 run_result.mapped_entry.guest_exit_code, kExpectedExit,
                 run_result.mapped_entry.final_rip,
                 run_result.final_context.guest_thread);
    Fail("run-mapped-entry", run_status);
  }
  Require(unbind_status == LSX4_FEX_STATUS_OK, "unbind-host-thread",
          unbind_status);

  Lsx4Fex2608ProofMetricsV1 proof_metrics{
      .struct_size = sizeof(Lsx4Fex2608ProofMetricsV1),
      .abi_version = LSX4_FEX2608_PROOF_METRICS_ABI_V1,
  };
  constexpr uint64_t kUnprovableProofMetrics =
      LSX4_FEX2608_PROOF_EXECUTED_DISPATCHER_ENTRIES |
      LSX4_FEX2608_PROOF_COMPILED_GUEST_BYTES |
      LSX4_FEX2608_PROOF_COMPILED_HELPER_SITES |
      LSX4_FEX2608_PROOF_COMPILED_DMB_SITES;
  Require(query_proof_metrics(create_result.runtime, &proof_metrics) ==
                  LSX4_FEX_STATUS_OK &&
              proof_metrics.status == LSX4_FEX_STATUS_OK &&
              proof_metrics.struct_size == sizeof(proof_metrics) &&
              proof_metrics.requested_mask != 0 &&
              proof_metrics.sampled_mask == 0 &&
              (proof_metrics.unavailable_mask & kUnprovableProofMetrics) ==
                  kUnprovableProofMetrics,
          "proof-metrics-common-contract");
  std::fprintf(stderr,
               "FEX2608_PROOF_METRICS mode=%u valid=0x%" PRIx64
               " unavailable=0x%" PRIx64 " epoch=%" PRIu64
               " sequence=%" PRIu64 " guest_entries=%" PRIu64
               " block_entries=%" PRIu64 " compiled_guest=%" PRIu64
               " translations=%" PRIu64 " native_blocks=%" PRIu64
               " native_bytes=%" PRIu64 " spills=%" PRIu64
               " spill_sites=%" PRIu64 " fills=%" PRIu64 "\n",
               proof_metrics.mode, proof_metrics.valid_mask,
               proof_metrics.unavailable_mask, proof_metrics.epoch,
               proof_metrics.sequence,
               proof_metrics.executed_guest_instruction_entries,
               proof_metrics.executed_ir_block_entries,
               proof_metrics.compiled_guest_instruction_sites,
               proof_metrics.translation_units,
               proof_metrics.published_native_blocks,
               proof_metrics.published_native_block_bytes,
               proof_metrics.compiled_spill_slots,
               proof_metrics.compiled_spill_sites,
               proof_metrics.compiled_fill_sites);
  const char* proof_mode =
      std::getenv("LSX4_FEX2608_DIAG_PROOF_METRICS");
  if (proof_mode == nullptr) {
    Require(proof_metrics.mode == LSX4_FEX2608_PROOF_METRICS_DISABLED &&
                proof_metrics.valid_mask == 0,
            "proof-metrics-default-off");
  } else if (std::strcmp(proof_mode, "static") == 0) {
    Require(proof_metrics.mode == LSX4_FEX2608_PROOF_METRICS_STATIC &&
                proof_metrics.valid_mask != 0 &&
                proof_metrics.dynamic_mask == 0 &&
                proof_metrics.translation_units != 0 &&
                proof_metrics.compiled_guest_instruction_sites != 0 &&
                proof_metrics.published_native_blocks != 0,
            "proof-metrics-static-contract");
  } else if (std::strcmp(proof_mode, "dynamic") == 0 ||
             std::strcmp(proof_mode, "1") == 0) {
    Require(proof_metrics.mode == LSX4_FEX2608_PROOF_METRICS_DYNAMIC &&
                proof_metrics.dynamic_mask != 0 &&
                proof_metrics.executed_ir_block_entries != 0 &&
                (proof_metrics.valid_mask &
                 LSX4_FEX2608_PROOF_EXECUTED_GUEST_INSTRUCTION_ENTRIES) == 0 &&
                (proof_metrics.unavailable_mask &
                 LSX4_FEX2608_PROOF_EXECUTED_GUEST_INSTRUCTION_ENTRIES) != 0,
            "proof-metrics-dynamic-contract");
  }

  for (unsigned p = 0; p != 32; ++p) {
    const bool expected = p == 0 || p == 1 || p == 2 || p == 5 || p == 3 || p == 4 || p == 6 || p == 7 ||
      p == 9 || p == 10 || p == 12 || p == 13 || p == 15 || p == 16 ||
      p == 18 || p == 19 || p == 21 || p == 22 || p == 25 || p == 26 || p == 28 || p == 29;
    const std::size_t index = (reinterpret_cast<std::uintptr_t>(test_data + p * 4096) >> 12) & ((1ULL << 28) - 1);
    bool marked = false;
    for (unsigned slot = 0; slot < 32; ++slot) marked |= dirty_table[(std::size_t{slot} << 28) + index] != 0;
    Require(marked == expected, "private-tables-union", p);
  }
  Require(test_data[18 * 4096 + 4090] == 0xa7 && test_data[19 * 4096 + 25] == 0xa7,
          "rep-stos-contents");
  Require(test_data[28 * 4096 + 4085] == 0xb6 && test_data[29 * 4096 + 4] == 0xb6,
          "backward-rep-stos-contents");
  std::puts("L68_PRIVATE_DIRTY_JIT PASS scalar=1,2,4,8 vector=16,32 stack=8,16 rep=forward,backward flags=preserved");
  const std::size_t first_page = (reinterpret_cast<std::uintptr_t>(test_data) >> 12) & ((1ULL << 28) - 1);
  unsigned first_private = 0;
  for (unsigned slot = 1; slot < 32; ++slot) if (dirty_table[(std::size_t{slot} << 28) + first_page]) ++first_private;
  Require(first_private == 1 && dirty_table[first_page] == 0, "scalar-private-host-isolation");
  Require(api.release_guest_thread(create_result.runtime, &identity) == 0, "release-first-thread");
  bool seen[32]{};
  for (unsigned slot = 1; slot < 32; ++slot) seen[slot] = dirty_table[(std::size_t{slot} << 28) + first_page] != 0;
  bool overflow_seen = false;
  for (unsigned iteration = 0; iteration < 35; ++iteration) {
    std::memset(test_data, 0, test_bytes);
    for (unsigned slot = 0; slot < 32; ++slot) {
      std::memset(dirty_table + (std::size_t{slot} << 28) + first_page, 0, 32);
    }
    identity.guest_thread = kGuestThread + iteration + 1;
    Require(api.bind_host_thread(create_result.runtime, &identity) == 0, "bind-next-thread");
    Lsx4Fex2608RunMappedEntryResultV2 next{};
    next.struct_size = sizeof(next); next.abi_version = LSX4_FEX2608_RUNTIME_BRIDGE_ABI_V2;
    Require(api.run_mapped_entry(create_result.runtime, &run_request, &next) == 0 &&
            next.mapped_entry.status == 0 && next.mapped_entry.guest_exit_code == kExpectedExit,
            "run-next-thread", iteration);
    Require(api.unbind_host_thread(create_result.runtime) == 0, "unbind-next-thread");
    Require(api.release_guest_thread(create_result.runtime, &identity) == 0, "release-next-thread");
    unsigned count = 0;
    for (unsigned slot = 0; slot < 32; ++slot) if (dirty_table[(std::size_t{slot} << 28) + first_page]) {
      ++count;
      if (slot == 0) overflow_seen = true;
      else { Require(!seen[slot], "private-slot-not-reused", slot); seen[slot] = true; }
    }
    Require(count == 1, "one-scalar-writer-slot", count);
  }
  Require(overflow_seen, "shared-overflow-exercised");
  std::puts("L68_PRIVATE_TABLES_JIT PASS widths=1,2,4,8,16,32 page-tails stack rep flags isolated-writers retired-slot-no-reuse overflow");
  Require(munmap(stack, stack_size) == 0, "stack-munmap");
  Require(munmap(code, page_size) == 0, "code-munmap");
  std::printf("FEX2608_STAGED_JIT_SMOKE PASS exit=0x%" PRIx64
              " rip=0x%" PRIx64 "\n",
              run_result.mapped_entry.guest_exit_code,
              run_result.mapped_entry.final_rip);
  std::fflush(stdout);
  std::fflush(stderr);





  std::_Exit(EXIT_SUCCESS);
}
