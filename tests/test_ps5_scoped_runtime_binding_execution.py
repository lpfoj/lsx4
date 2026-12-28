"""Run production scoped export policy and runtime binding with observable doubles."""
from pathlib import Path
import unittest

from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "src/executor/ps5_desktop/runtime_api.cpp"


def included_header(name):
    text = (ROOT / "src/executor/ps5_desktop" / name).read_text(encoding="utf-8")
    return text.replace('"ps5_desktop/nextgen_loader.h"',
                        '"' + (ROOT / "funnel-arm/src/ps5_desktop/nextgen_loader.h").as_posix() + '"')


class Ps5ScopedRuntimeBinding(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_typed_tls_provider_snapshot_never_uses_hle_or_address_fallback(self):
        runtime = RUNTIME.read_text(encoding="utf-8")
        context = execution.block(runtime, "struct LoaderBindingContext {") + ";"
        bind = execution.block(runtime, "int LoaderBindTlsImport(")
        self.execute(included_header("scoped_import_policy.h") + r'''
#include <cassert>
using namespace Funnel::Ps5Desktop;
using namespace Lsx4::Ps5Desktop;
''' + context + '\n' + bind + r'''
int main() {
 LoaderBindingContext ctx;
 LoaderSymbolScope scope{"provider","tlslib",0x0101,1};
 LoaderTlsSymbol value{99,99,99,99,99};
 auto call=[&](uint32_t flags=LoaderImportTls) {
  return LoaderBindTlsImport(&ctx,"tls",&scope,flags,&value);
 };
 assert(call()==LoaderBindError && value.module_id==0);
 ctx.scoped_imports=true;
 assert(call()==LoaderBindDeferred);
 LoadedSymbol sym{"tls",0xdeadbeef,8,scope,LoaderImportTls,{17,0,512,128,8}};
 // Data/function with the same NID cannot satisfy a typed TLS request.
 auto other=sym;other.kind=LoaderImportData;ctx.scoped_exports.push_back(other);
 assert(call()==LoaderBindDeferred);
 other=sym;other.scope.module="wrong";ctx.scoped_exports.push_back(other);
 other=sym;other.scope.library="wrong";ctx.scoped_exports.push_back(other);
 other=sym;++other.scope.library_version;ctx.scoped_exports.push_back(other);
 other=sym;++other.scope.module_version;ctx.scoped_exports.push_back(other);
 assert(call()==LoaderBindDeferred);
 ctx.scoped_exports.push_back(sym);
 assert(call()==LoaderBindResolved && value==sym.tls && value.offset==0);
 ctx.rebind_only=true;
 assert(call(LoaderImportTls|LoaderImportRebind|LoaderImportWeak)==LoaderBindResolved);
 // Same coordinates are aliases; a different module ID/static placement is ambiguous.
 ctx.scoped_exports.push_back(sym);
 assert(call()==LoaderBindResolved);
 ++ctx.scoped_exports.back().tls.module_id;
 assert(call()==LoaderBindError && value.module_id==0);
 ctx.scoped_exports.back()=sym;++ctx.scoped_exports.back().tls.static_offset;
 assert(call()==LoaderBindError);
 ctx.scoped_exports.pop_back();
 for(auto flags:{0u,uint32_t(LoaderImportFunction),uint32_t(LoaderImportTls|LoaderImportData),0x80000004u})
  assert(call(flags)==LoaderBindDeferred);
 assert(LoaderBindTlsImport(nullptr,"tls",&scope,LoaderImportTls,&value)==LoaderBindError);
 assert(LoaderBindTlsImport(&ctx,nullptr,&scope,LoaderImportTls,&value)==LoaderBindError);
 assert(LoaderBindTlsImport(&ctx,"tls",nullptr,LoaderImportTls,&value)==LoaderBindError);
 assert(LoaderBindTlsImport(&ctx,"tls",&scope,LoaderImportTls,nullptr)==LoaderBindError);
}
''')

    def test_mapping_unsafe_quarantines_candidate_while_clean_failure_rolls_back(self):
        runtime = RUNTIME.read_text(encoding="utf-8")
        rebind = execution.block(runtime, "bool RebindProgramFamily(")
        load = execution.block(runtime, 'extern "C" int executor_lsx4_ps5_runtime_load_module(')
        failure = execution.block(load, "if (!RebindProgramFamily(owner_handle, error))")
        guards = []
        for name, signature in (
            ("Execute", 'extern "C" int executor_lsx4_ps5_runtime_execute('),
            ("LoadEboot", 'extern "C" int executor_lsx4_ps5_runtime_load_eboot('),
            ("LoadModule", 'extern "C" int executor_lsx4_ps5_runtime_load_module('),
            ("Unload", 'extern "C" int executor_lsx4_ps5_runtime_unload_eboot('),
            ("StartModule", 'extern "C" int executor_lsx4_ps5_runtime_start_module('),
            ("StopModule", 'extern "C" int executor_lsx4_ps5_runtime_stop_module('),
            ("LaunchEboot", 'extern "C" int executor_lsx4_ps5_runtime_launch_eboot('),
            ("CreateThread", 'extern "C" int executor_lsx4_ps5_runtime_create_thread_context('),
            ("DestroyThread", 'extern "C" int executor_lsx4_ps5_runtime_destroy_thread_context('),
        ):
            function = execution.block(runtime, signature)
            marker = ("if (g_ps5_execution_depth != 0 ||" if name == "Unload" else
                      "if (g_runtime.rebind_poisoned.load(")
            guard = execution.block(function, marker)
            guards.append(f"int Guard{name}(Lsx4Ps5GuestResult* result) {{\n{guard}\nreturn 123;\n}}")
        self.execute(included_header("scoped_import_policy.h") + '\n#include "' +
                     (ROOT / "src/executor/ps5_desktop/runtime_api.h").as_posix() + '"\n' + r'''
#include <algorithm>
#include <atomic>
#include <cassert>
#include <mutex>
using namespace Funnel::Ps5Desktop;
std::atomic<bool>* poison_ptr = nullptr;
std::atomic<bool>* shutdown_ptr = nullptr;
bool require_poison_on_unlock = false;
struct ObservableMutex {
    bool held = false;
    void lock() { assert(!held); held = true; }
    void unlock() {
        assert(held);
        if (require_poison_on_unlock) assert(poison_ptr->load() && shutdown_ptr->load());
        held = false;
    }
};
struct LoadedProgram { uint64_t handle{}, owner_handle{}; LoadedImage image; };
struct Runtime {
    ObservableMutex mutex;
    bool initialized = true;
    std::atomic<bool> shutdown_requested{}, rebind_poisoned{};
    std::vector<LoadedProgram> programs;
    std::string status;
} g_runtime;
uint32_t g_ps5_execution_depth = 0;
int detailed_calls = 0, rollbacks = 0, unloads = 0, wakes = 0;
ImportRebindOutcome next_outcome = ImportRebindOutcome::Success;
struct LoaderBindingContext { uint64_t owner_handle; bool rebind_only; };
LoaderBindingContext SnapshotLoaderContext(uint64_t owner, bool rebind) { return {owner,rebind}; }
LoaderHost Ps5LoaderHost(LoaderBindingContext*) { return {}; }
bool ProgramBelongsToOwner(const LoadedProgram& p, uint64_t owner) { return p.handle==owner || p.owner_handle==owner; }
namespace Funnel::Ps5Desktop {
ImportRebindOutcome RebindNextGenImportFamilyDetailed(const LoaderHost&,
    std::span<LoadedImage* const> images, std::string& error) {
    assert(g_runtime.mutex.held && images.size()==2);
    assert(images[0]->base==0x7000 && images[1]->base==0x8000);
    ++detailed_calls; error="injected failure"; return next_outcome;
}
void UnloadNextGenExecutable(const LoaderHost&, LoadedImage& image) noexcept {
    assert(!g_runtime.mutex.held && image.base==0x8000); ++unloads; image={};
}
}
void RollbackLateTlsModuleLocked(uint64_t owner, uint64_t handle, const LoadedImage& image) {
    assert(g_runtime.mutex.held && owner==7 && handle==8 && image.base==0x8000); ++rollbacks;
}
void ClearRuntimePauseForShutdown() { assert(!g_runtime.mutex.held); ++wakes; }
void SetRuntimeStatus(std::string message) { g_runtime.status=std::move(message); }
''' + rebind + r'''
int LoadFailureStep() {
    constexpr uint64_t owner_handle=7,handle=8;
    LoaderHost host;std::string error;
''' + failure + r'''
    return LSX4_PS5_EXECUTE_OK;
}
''' + '\n'.join(guards) + r'''
void Populate() {
    g_runtime.programs.clear();
    for (uint64_t handle : {7,8,9}) {
        LoadedProgram p;p.handle=handle;p.owner_handle=handle==8?7:0;
        p.image.base=handle*0x1000;g_runtime.programs.push_back(std::move(p));
    }
    g_runtime.rebind_poisoned=false;g_runtime.shutdown_requested=false;
    require_poison_on_unlock=false;rollbacks=unloads=wakes=detailed_calls=0;
}
int main() {
    poison_ptr=&g_runtime.rebind_poisoned;shutdown_ptr=&g_runtime.shutdown_requested;
    Populate();next_outcome=ImportRebindOutcome::CleanFailure;
    assert(LoadFailureStep()==LSX4_PS5_EXECUTE_INTERNAL_ERROR);
    assert(rollbacks==1 && unloads==1 && wakes==0 && detailed_calls==1);
    assert(g_runtime.programs.size()==2 && g_runtime.programs[0].handle==7 && g_runtime.programs[1].handle==9);
    assert(!g_runtime.rebind_poisoned && !g_runtime.shutdown_requested);
    Populate();next_outcome=ImportRebindOutcome::MappingStateUnsafe;require_poison_on_unlock=true;
    assert(LoadFailureStep()==LSX4_PS5_EXECUTE_INTERNAL_ERROR);
    assert(rollbacks==0 && unloads==0 && wakes==1 && detailed_calls==1);
    assert(g_runtime.programs.size()==3 && g_runtime.programs[1].image.base==0x8000);
    assert(g_runtime.rebind_poisoned && g_runtime.shutdown_requested);
    assert(g_runtime.status.find("full reset required")!=std::string::npos);
    // All public admission/cleanup gates preserve the quarantined images.
    Lsx4Ps5GuestResult result;
    assert(GuardExecute(&result)==LSX4_PS5_EXECUTE_INTERNAL_ERROR);
    assert(result.status==LSX4_PS5_EXECUTE_INTERNAL_ERROR);
    assert(GuardLoadEboot(&result)==LSX4_PS5_EXECUTE_INTERNAL_ERROR);
    assert(GuardLoadModule(&result)==LSX4_PS5_EXECUTE_INTERNAL_ERROR);
    assert(GuardUnload(&result)==LSX4_PS5_EXECUTE_INTERNAL_ERROR);
    assert(GuardStartModule(&result)==LSX4_PS5_EXECUTE_INTERNAL_ERROR);
    assert(GuardStopModule(&result)==LSX4_PS5_EXECUTE_INTERNAL_ERROR);
    assert(GuardLaunchEboot(&result)==LSX4_PS5_EXECUTE_INTERNAL_ERROR);
    assert(GuardCreateThread(&result)==LSX4_PS5_EXECUTE_INTERNAL_ERROR);
    assert(GuardDestroyThread(&result)==LSX4_PS5_EXECUTE_INTERNAL_ERROR);
    assert(g_runtime.programs.size()==3 && rollbacks==0 && unloads==0);
    std::string error;
    assert(!RebindProgramFamily(7,error) && detailed_calls==1); // cannot retry poisoned session
    Populate();next_outcome=ImportRebindOutcome::Success;
    assert(LoadFailureStep()==LSX4_PS5_EXECUTE_OK);
    assert(g_runtime.programs.size()==3 && rollbacks==0 && unloads==0 && wakes==0);
    assert(GuardExecute(&result)==123 && GuardLoadEboot(&result)==123);
    assert(GuardLoadModule(&result)==123 && GuardUnload(&result)==123);
    assert(GuardStartModule(&result)==123 && GuardStopModule(&result)==123);
    assert(GuardLaunchEboot(&result)==123 && GuardCreateThread(&result)==123);
    assert(GuardDestroyThread(&result)==123);
    g_ps5_execution_depth=1;
    assert(GuardUnload(&result)==LSX4_PS5_EXECUTE_INTERNAL_ERROR);
}
''')

    def test_weak_scoped_probe_readiness_keeps_reporting_counts(self):
        runtime = RUNTIME.read_text(encoding="utf-8")
        probe = execution.block(runtime, "bool FillGameProbeLocked(")

        probe = probe.replace("std::ranges::contains", "TestContains")
        self.execute(included_header("scoped_import_policy.h") + '\n#include "' +
                     (ROOT / "src/executor/ps5_desktop/runtime_api.h").as_posix() + '"\n' + r'''
#include <algorithm>
#include <atomic>
#include <cassert>
#include <filesystem>
#include <sstream>
using namespace Funnel::Ps5Desktop;
struct LoadedProgram {
    uint64_t handle{}, owner_handle{};
    bool module{}, module_scan_complete{};
    uint32_t discovered_modules{}, failed_modules{};
    LoadedImage image;
};
struct Runtime {
    std::atomic<bool> scoped_imports{};
    std::atomic<bool> rebind_poisoned{};
    std::vector<LoadedProgram> programs;
    Lsx4Ps5RuntimeCallbacks callbacks;
} g_runtime;
template<class Range, class Value> bool TestContains(const Range& range, const Value& value) {
    return std::ranges::find(range, value) != range.end();
}
bool ProgramBelongsToOwner(const LoadedProgram& program, uint64_t owner) {
    return program.handle == owner || program.owner_handle == owner;
}
std::string ProgramFileName(const LoadedProgram&) { return "eboot.bin"; }
std::string LowerAscii(std::string name) { return name; }
''' + probe + r'''
int main() {
    LoadedProgram owner; owner.handle = 7; owner.module_scan_complete = true;
    g_runtime.programs.push_back(owner);
    g_runtime.scoped_imports = true;
    for (uint32_t kind : {LoaderImportFunction, LoaderImportData, LoaderImportTls}) {
        ImportedRelocation import; import.name = "optional";
        import.scope = {"module", "library", 0x0101, 1};
        import.flags = kind | LoaderImportWeak;
        g_runtime.programs[0].image.deferred_imports = {import};
        Lsx4Ps5GameProbeReport report; std::string text;
        assert(FillGameProbeLocked(7, report, text));
        assert(bool(report.flags & LSX4_PS5_GAME_READY_TO_LAUNCH) == (kind != LoaderImportTls));
        assert(report.deferred_function_imports == (kind == LoaderImportFunction ? 1 : 0));
        assert(report.unresolved_data_imports == (kind == LoaderImportFunction ? 0 : 1));
        assert(text.find("optional") != std::string::npos);
        g_runtime.programs[0].image.deferred_imports[0].flags = kind;
        assert(FillGameProbeLocked(7, report, text));
        assert(!(report.flags & LSX4_PS5_GAME_READY_TO_LAUNCH));
        // Empty scope remains legacy, not silently optional in strict mode.
        g_runtime.programs[0].image.deferred_imports[0].flags |= LoaderImportWeak;
        g_runtime.programs[0].image.deferred_imports[0].scope = {};
        assert(FillGameProbeLocked(7, report, text));
        assert(!(report.flags & LSX4_PS5_GAME_READY_TO_LAUNCH));
        g_runtime.scoped_imports = false;
        g_runtime.callbacks.invoke_hle = +[](void*, const Lsx4Ps5HleCall*) -> uint64_t { return 0; };
        assert(FillGameProbeLocked(7, report, text));
        assert(report.flags & LSX4_PS5_GAME_READY_TO_LAUNCH);
        g_runtime.scoped_imports = true;
    }
    g_runtime.programs[0].image.deferred_imports.clear();
    g_runtime.rebind_poisoned = true;
    Lsx4Ps5GameProbeReport poisoned_report; std::string poisoned_text;
    assert(FillGameProbeLocked(7, poisoned_report, poisoned_text));
    assert(!(poisoned_report.flags & LSX4_PS5_GAME_READY_TO_LAUNCH));
}
''')

    def test_reset_diagnostic_clear_follows_join_and_cannot_poison_next_session(self):
        runtime = RUNTIME.read_text(encoding="utf-8")
        reset = execution.block(runtime, 'extern "C" void executor_lsx4_ps5_runtime_reset()')
        clear_start = reset.index("g_runtime.scoped_imports = false;")
        clear_end = reset.index("g_runtime.scoped_dispatch_failed.store(false", clear_start)
        clear_end = reset.index(";", clear_end) + 1
        clear = reset[clear_start:clear_end]
        self.assertGreater(clear_start, reset.index("thread.join();"))
        self.assertEqual(reset.count("scoped_dispatch_failed.store(false"), 1)
        initialize = execution.block(runtime, 'extern "C" int executor_lsx4_ps5_runtime_initialize(')
        self.assertLess(initialize.index("executor_lsx4_ps5_runtime_reset();"),
                        initialize.index("g_runtime.initialized = true;"))
        self.execute(r'''
#include <atomic>
#include <cassert>
#include <thread>
struct Runtime {
    std::atomic<bool> scoped_imports{true}, scoped_dispatch_failed{};
} g_runtime;
int main() {
    std::atomic<bool> finishing{false};
    std::thread in_flight([&] {
        // Deterministic late HLE failure: published while reset drains threads.
        while (!finishing.load(std::memory_order_acquire)) std::this_thread::yield();
        g_runtime.scoped_dispatch_failed.store(true, std::memory_order_release);
    });
    finishing.store(true, std::memory_order_release);
    in_flight.join();
    assert(g_runtime.scoped_dispatch_failed.load());
''' + clear + r'''
    assert(!g_runtime.scoped_dispatch_failed.load() && !g_runtime.scoped_imports.load());
    g_runtime.scoped_imports = true;
    assert(!g_runtime.scoped_dispatch_failed.load());
}
''')

    def test_unresolved_strong_imports_and_execute_admission_status(self):
        runtime = RUNTIME.read_text(encoding="utf-8")
        execute = execution.block(runtime, 'extern "C" int executor_lsx4_ps5_runtime_execute(')
        gate_start = execute.index("if (g_runtime.scoped_imports && std::ranges::any_of(")

        gate = execute[gate_start:execute.index("        const auto thread =", gate_start)]
        result_start = execute.index("result->status = (g_runtime.scoped_dispatch_failed.load(")
        result_end = execute.index("return result->status;", result_start) + len("return result->status;")
        final_status = execute[result_start:result_end]

        self.assertLess(execute.index(gate), execute.index("ExecutePs5FexGuest("))
        self.assertLess(execute.index(gate), execute.index("Lsx4::Translation::ExecuteGuest("))
        self.assertIn("std::atomic<bool> scoped_imports{};", runtime)
        self.assertIn("std::atomic<bool> scoped_dispatch_failed{};", runtime)
        self.execute(included_header("scoped_import_policy.h") + '\n#include "' +
                     (ROOT / "src/executor/ps5_desktop/runtime_api.h").as_posix() + '"\n' + r'''
#include <algorithm>
#include <atomic>
#include <cassert>
using namespace Funnel::Ps5Desktop;
using namespace Lsx4::Ps5Desktop;
struct LoadedProgram { LoadedImage image; };
struct Runtime {
    std::atomic<bool> scoped_imports{};
    std::atomic<bool> scoped_dispatch_failed{};
    std::atomic<bool> rebind_poisoned{};
    std::vector<LoadedProgram> programs;
} g_runtime;
int Admit(Lsx4Ps5GuestResult* result) {
''' + gate + r'''
    return 123; // Sentinel: control reached the backend boundary.
}
int Finalize(Lsx4Ps5GuestResult* result) {
''' + final_status + r'''
}
int main() {
    LoadedImage image;
    assert(!HasUnresolvedStrongScopedImports(image));
    ImportedRelocation import;
    import.name = "missing";
    for (uint32_t kind : {LoaderImportFunction, LoaderImportData, LoaderImportTls}) {
        import.flags = kind;
        import.scope = {"module", "library", 0x0101, 1};
        image.deferred_imports = {import};
        assert(HasUnresolvedStrongScopedImports(image));
        image.deferred_imports[0].flags |= LoaderImportWeak;
        assert(HasUnresolvedStrongScopedImports(image) == (kind == LoaderImportTls));
        image.deferred_imports[0].flags = kind | LoaderImportRebind;
        assert(HasUnresolvedStrongScopedImports(image));
        image.deferred_imports[0].scope = {};
        assert(!HasUnresolvedStrongScopedImports(image)); // legacy name-only
    }
    import.flags = LoaderImportFunction;
    import.scope = {"", "library", 0x0101, 1};
    image.deferred_imports = {import};
    assert(HasUnresolvedStrongScopedImports(image)); // malformed partial scope is not legacy
    image.deferred_imports[0].scope = {"module", "", 0x0101, 1};
    assert(HasUnresolvedStrongScopedImports(image));
    g_runtime.programs = {{LoadedImage{}}, {image}};
    Lsx4Ps5GuestResult result;
    assert(Admit(&result) == 123); // default legacy behavior unchanged
    g_runtime.scoped_imports = true;
    assert(Admit(&result) == LSX4_PS5_EXECUTE_BACKEND_NOT_READY);
    assert(result.status == LSX4_PS5_EXECUTE_BACKEND_NOT_READY);
    g_runtime.programs.back().image.deferred_imports[0].flags |= LoaderImportWeak;
    assert(Admit(&result) == 123);
    g_runtime.programs.back().image.deferred_imports.clear();
    assert(Admit(&result) == 123);
    assert(Finalize(&result) == LSX4_PS5_EXECUTE_OK);
    g_runtime.scoped_dispatch_failed = true;
    assert(Finalize(&result) == LSX4_PS5_EXECUTE_INTERNAL_ERROR);
    assert(result.status == LSX4_PS5_EXECUTE_INTERNAL_ERROR);
    g_runtime.scoped_dispatch_failed = false; g_runtime.rebind_poisoned = true;
    assert(Finalize(&result) == LSX4_PS5_EXECUTE_INTERNAL_ERROR);
}
''')

    def test_unhandled_scoped_dispatch_fails_closed_without_legacy_callback(self):
        runtime = RUNTIME.read_text(encoding="utf-8")
        invoke = execution.block(runtime, "std::uint64_t InvokeRuntimeHle(const HleBridgeRequest& request)")
        self.execute('\n#include "' +
                     (ROOT / "src/executor/ps5_desktop/runtime_api.h").as_posix() + '"\n' +
                     '#include "' + (ROOT / "funnel-arm/src/ps5_desktop/nextgen_loader.h").as_posix() + '"\n' + r'''
#include <algorithm>
#include <array>
#include <atomic>
#include <cassert>
#include <cstdio>
#include <mutex>
#include <string>
#include <string_view>
#include <unordered_map>
using namespace Funnel::Ps5Desktop;
struct HleBridgeRequest {
    uint64_t function{}, guest_stack{};
    std::array<uint64_t,6> integer_arguments{};
    std::array<uint64_t,8> floating_arguments{};
};
struct ObservableMutex {
    int locks = 0;
    bool held = false;
    void lock() { assert(!held); held = true; ++locks; }
    void unlock() { assert(held); held = false; }
};
struct Binding { LoaderSymbolScope scope; };
struct Runtime {
    ObservableMutex mutex;
    std::atomic<bool> scoped_imports{}, scoped_dispatch_failed{}, shutdown_requested{};
    std::unordered_map<uint64_t, Binding> hle_bindings;
} g_runtime;
int callback_calls = 0, completed = 0, resumed = 0, builtin_calls = 0;
uint64_t completion_value = 0;
bool handled = false;
std::string status;
HleBridgeRequest expected;
bool WaitForRuntimeResume() { ++resumed; return true; }
bool TryInvokeBuiltinHle(const HleBridgeRequest&, uint64_t& result) {
    ++builtin_calls; result = 0x1234; return handled;
}
uint64_t Callback(void*, const Lsx4Ps5HleCall* call) {
    ++callback_calls;
    assert(call->function == expected.function && call->guest_stack == expected.guest_stack);
    assert(std::equal(expected.integer_arguments.begin(), expected.integer_arguments.end(), call->integer_arguments));
    assert(std::equal(expected.floating_arguments.begin(), expected.floating_arguments.end(), call->floating_arguments));
    return 0x5678;
}
Lsx4Ps5RuntimeCallbacks SnapshotCallbacks() {
    Lsx4Ps5RuntimeCallbacks callbacks; callbacks.invoke_hle = &Callback; return callbacks;
}
void SetRuntimeStatus(std::string_view message) { status = message; }
bool CompletePs5GuestExecution(uint64_t value) {
    assert(!g_runtime.mutex.held);
    ++completed; completion_value = value; return true;
}
bool Ps5TraceHleEnabled() { return false; }
std::string_view HleSymbol(uint64_t) { return "test"; }
''' + invoke + r'''
int main() {
    expected.function = 0x1000; expected.guest_stack = 0x9000;
    expected.integer_arguments = {1,2,3,4,5,6};
    expected.floating_arguments = {7,8,9,10,11,12,13,14};
    g_runtime.hle_bindings.emplace(expected.function, Binding{{"module", "library", 0x0101, 1}});
    // The disabled diagnostic route retains the previous callback, even if a
    // test deliberately leaves a scoped binding in its mocked state.
    assert(InvokeRuntimeHle(expected) == 0x5678);
    assert(callback_calls == 1 && g_runtime.mutex.locks == 0);
    g_runtime.scoped_imports = true;
    handled = true;
    g_runtime.mutex.held = true; // already-handled calls must not lock this mutex
    assert(InvokeRuntimeHle(expected) == 0x1234);
    assert(callback_calls == 1 && g_runtime.mutex.locks == 0);
    g_runtime.mutex.held = false;
    handled = false;
    const auto failure = static_cast<uint64_t>(LSX4_PS5_EXECUTE_INTERNAL_ERROR);
    assert(InvokeRuntimeHle(expected) == failure);
    assert(callback_calls == 1 && completed == 1 && completion_value == failure);
    assert(g_runtime.scoped_dispatch_failed && g_runtime.shutdown_requested);
    assert(status == "PS5 scoped HLE provider has no implementation");
    assert(g_runtime.mutex.locks == 1 && !g_runtime.mutex.held);
    g_runtime.scoped_dispatch_failed = false; g_runtime.shutdown_requested = false;
    // Legacy/unbound thunks in an opted-in runtime do not become scoped by fiat.
    g_runtime.hle_bindings.at(expected.function).scope = {};
    assert(InvokeRuntimeHle(expected) == 0x5678 && callback_calls == 2);
    assert(!g_runtime.scoped_dispatch_failed && !g_runtime.shutdown_requested && completed == 1);
    g_runtime.hle_bindings.clear();
    assert(InvokeRuntimeHle(expected) == 0x5678 && callback_calls == 3);
    assert(!g_runtime.scoped_dispatch_failed && !g_runtime.shutdown_requested && completed == 1);
    assert(resumed == 5 && builtin_calls == 5);
}
''')

    def test_guest_export_exact_identity_kind_duplicates_and_ambiguity(self):
        self.execute(included_header("scoped_import_policy.h") + r'''
#include <cassert>
using namespace Funnel::Ps5Desktop;
using namespace Lsx4::Ps5Desktop;
int main() {
    LoaderSymbolScope a{"moduleA", "libA", 0x0101, 1};
    auto b = a; b.module = "moduleB";
    auto c = a; c.library = "libB";
    auto d = a; ++d.module_version;
    auto e = a; ++e.library_version;
    std::vector<LoadedSymbol> exports{
        {"sameNid", 0x1000, 16, b, LoaderImportFunction},
        {"sameNid", 0x2000, 16, c, LoaderImportFunction},
        {"sameNid", 0x3000, 16, d, LoaderImportFunction},
        {"sameNid", 0x4000, 16, e, LoaderImportFunction},
        {"sameNid", 0x5000, 16, a, LoaderImportData},
        {"sameNid", 0x6000, 16, a, LoaderImportFunction},
    };
    auto found = FindScopedGuestExport(exports, "sameNid", a, LoaderImportFunction);
    assert(found.status == ScopedExportStatus::Found && found.symbol->address == 0x6000);
    found = FindScopedGuestExport(exports, "sameNid", a, LoaderImportData);
    assert(found.status == ScopedExportStatus::Found && found.symbol->address == 0x5000);
    for (auto flags : {0u, uint32_t(LoaderImportTls),
                       uint32_t(LoaderImportFunction | LoaderImportData),
                       uint32_t(LoaderImportFunction | 0x80000000u)}) {
        assert(FindScopedGuestExport(exports, "sameNid", a, flags).status == ScopedExportStatus::Missing);
    }
    assert(FindScopedGuestExport(exports, "unknown", a, LoaderImportFunction).status == ScopedExportStatus::Missing);
    assert(FindScopedGuestExport(exports, "", a, LoaderImportFunction).status == ScopedExportStatus::Missing);
    assert(FindScopedGuestExport(exports, "sameNid", {}, LoaderImportFunction).status == ScopedExportStatus::Missing);
    exports.push_back(exports.back()); // identical alias is not ambiguous
    found = FindScopedGuestExport(exports, "sameNid", a, LoaderImportFunction | LoaderImportRebind | LoaderImportWeak);
    assert(found.status == ScopedExportStatus::Found && found.symbol->address == 0x6000);
    exports.back().address = 0x6100;
    found = FindScopedGuestExport(exports, "sameNid", a, LoaderImportFunction);
    assert(found.status == ScopedExportStatus::Ambiguous && found.symbol == nullptr);
    exports.back().address = 0x6000; exports.back().size = 17;
    found = FindScopedGuestExport(exports, "sameNid", a, LoaderImportFunction);
    assert(found.status == ScopedExportStatus::Ambiguous && found.symbol == nullptr);
}
''')

    def test_runtime_scoped_callback_no_legacy_fallback_or_rebind_lock(self):
        runtime = RUNTIME.read_text(encoding="utf-8")
        context = execution.block(runtime, "struct LoaderBindingContext {") + ";"
        bind = execution.block(runtime, "int LoaderBindScopedImport(")
        tls_bind = execution.block(runtime, "int LoaderBindTlsImport(")
        host = execution.block(runtime, "Funnel::Ps5Desktop::LoaderHost Ps5LoaderHost(")
        config_path = (ROOT / "src/executor/ps5_desktop/runtime_api.h").as_posix()
        self.execute(included_header("scoped_import_policy.h") + "\n" +
                     included_header("hle_provider_registry.h") +
                     '\n#include "' + config_path + '"\n' + r'''
#include <cassert>
#include <mutex>
using namespace Funnel::Ps5Desktop;
using namespace Lsx4::Ps5Desktop;
struct ObservableMutex {
    int locks = 0;
    bool held = false;
    void lock() { assert(!held); held = true; ++locks; }
    void unlock() { assert(held); held = false; }
};
struct Runtime { ObservableMutex mutex; bool initialized = true; } g_runtime;
int legacy_calls = 0, stub_calls = 0;
bool prefer_builtin = false, fail_stub = false;
uint64_t stub_owner = 0;
LoaderSymbolScope stub_scope;
std::string stub_name;
bool PreferPs5BuiltinHle(std::string_view) { return prefer_builtin; }
uint64_t CreateHleStubLocked(uint64_t owner, const char* name, uint64_t native,
                             const LoaderSymbolScope* scope) {
    assert(g_runtime.mutex.held && native == 0 && scope != nullptr);
    ++stub_calls; stub_owner = owner; stub_scope = *scope; stub_name = name;
    return fail_stub ? 0 : 0xabcdef;
}
int LoaderBindImport(void*, const char*, uint32_t, uint64_t*, uint64_t*) {
    ++legacy_calls; return LoaderBindResolved;
}
int LoaderRegisterMapping(void*, uint64_t, uint64_t, uint32_t, const char*) { return 0; }
int LoaderUnregisterMapping(void*, uint64_t, uint64_t) { return 0; }
''' + context + '\n' + bind + '\n' + tls_bind + '\n' + host + r'''
int main() {
    LoaderBindingContext context;
    Lsx4Ps5RuntimeConfig config;
    assert(config.reserved == 0 && !context.scoped_imports);
    assert(Ps5LoaderHost().bind_scoped_import == nullptr);
    assert(Ps5LoaderHost(&context).bind_scoped_import == nullptr);
    assert(Ps5LoaderHost(&context).bind_import == &LoaderBindImport);
    LoaderSymbolScope audio{"libSceAudioOut", "libSceAudioOut", 0x0101, 1};
    uint64_t value = 99, size = 99;
    auto call = [&](const char* nid, const LoaderSymbolScope& scope, uint32_t flags = LoaderImportFunction) {
        value = size = 99;
        return LoaderBindScopedImport(&context, nid, &scope, flags, &value, &size);
    };
    assert(call("s1--uE9mBFw", audio) == LoaderBindError);
    assert(value == 0 && size == 0 && stub_calls == 0 && g_runtime.mutex.locks == 0);
    context.scoped_imports = true; context.owner_handle = 77;
    assert(Ps5LoaderHost(&context).bind_scoped_import == &LoaderBindScopedImport);
    // Runtime-owned data is scoped, typed and remains available during rebind.
    LoaderSymbolScope kernel_scope{"libkernel","libkernel",0x0101,1};
    context.scoped_data_exports.push_back({"f7uOxY9mM1U",0x1800,16,kernel_scope,LoaderImportData});
    uint64_t object=0,object_size=0;
    context.rebind_only=true;g_runtime.mutex.held=true;
    assert(LoaderBindScopedImport(&context,"f7uOxY9mM1U",&kernel_scope,
       LoaderImportData|LoaderImportRebind,&object,&object_size)==LoaderBindResolved);
    assert(object==0x1800 && object_size==16 && g_runtime.mutex.locks==0);
    auto bad_kernel=kernel_scope;++bad_kernel.library_version;
    assert(LoaderBindScopedImport(&context,"f7uOxY9mM1U",&bad_kernel,
       LoaderImportData,&object,&object_size)==LoaderBindDeferred);
    assert(object==0 && object_size==0);
    assert(LoaderBindScopedImport(&context,"f7uOxY9mM1U",&kernel_scope,
       LoaderImportFunction,&object,&object_size)==LoaderBindDeferred);
    g_runtime.mutex.held=false;context.rebind_only=false;
    // A known NID under another provider or version must not allocate a thunk.
    auto wrong = audio; wrong.module = "libSceOther";
    assert(call("s1--uE9mBFw", wrong) == LoaderBindDeferred);
    wrong = audio; wrong.module_version = 0x0100;
    assert(call("s1--uE9mBFw", wrong) == LoaderBindDeferred);
    assert(call("s1--uE9mBFw", audio, LoaderImportData) == LoaderBindDeferred);
    assert(call("unknown", audio) == LoaderBindDeferred);
    assert(value == 0 && size == 0 && stub_calls == 0 && g_runtime.mutex.locks == 0);
    // A name-only export must never rescue a scoped missing provider.
    context.exports.push_back({"unknown", 0x777, 9, {}, LoaderImportFunction});
    assert(call("unknown", audio) == LoaderBindDeferred && value == 0);
    context.scoped_exports.push_back({"guest", 0x3000, 32, audio, LoaderImportFunction});
    assert(call("guest", audio) == LoaderBindResolved && value == 0x3000 && size == 32);
    context.scoped_exports.push_back({"guest", 0x3010, 32, audio, LoaderImportFunction});
    assert(call("guest", audio) == LoaderBindError && value == 0 && size == 0);
    context.scoped_exports.pop_back();
    // Rebind executes while the actual caller already holds this mutex.
    context.rebind_only = true; g_runtime.mutex.held = true;
    assert(call("s1--uE9mBFw", audio) == LoaderBindDeferred);
    assert(call("guest", audio) == LoaderBindResolved && value == 0x3000);
    assert(call("unknown", audio) == LoaderBindDeferred);
    assert(stub_calls == 0 && g_runtime.mutex.locks == 0);
    g_runtime.mutex.held = false; context.rebind_only = false;
    assert(call("s1--uE9mBFw", audio) == LoaderBindResolved && value == 0xabcdef);
    assert(stub_calls == 1 && stub_owner == 77 && stub_scope == audio && stub_name == "s1--uE9mBFw");
    assert(g_runtime.mutex.locks == 1 && !g_runtime.mutex.held && size == 0);
    // Guest precedence is retained unless explicitly builtin-preferred.
    context.scoped_exports.push_back({"s1--uE9mBFw", 0x8000, 12, audio, LoaderImportFunction});
    assert(call("s1--uE9mBFw", audio) == LoaderBindResolved && value == 0x8000 && stub_calls == 1);
    prefer_builtin = true;
    assert(call("s1--uE9mBFw", audio) == LoaderBindResolved && value == 0xabcdef && stub_calls == 2);
    // Preference cannot admit a wrong provider or an unknown NID.
    assert(call("s1--uE9mBFw", wrong) == LoaderBindDeferred && value == 0 && stub_calls == 2);
    assert(call("unknown", audio) == LoaderBindDeferred && value == 0);
    context.rebind_only = true; g_runtime.mutex.held = true;
    assert(call("s1--uE9mBFw", audio) == LoaderBindDeferred && stub_calls == 2);
    g_runtime.mutex.held = false; context.rebind_only = false;
    fail_stub = true;
    assert(call("s1--uE9mBFw", audio) == LoaderBindError && value == 0);
    g_runtime.initialized = false;
    assert(call("s1--uE9mBFw", audio) == LoaderBindError);
    assert(LoaderBindScopedImport(nullptr, "guest", &audio, LoaderImportFunction, &value, &size) == LoaderBindError);
    assert(LoaderBindScopedImport(&context, nullptr, &audio, LoaderImportFunction, &value, &size) == LoaderBindError);
    assert(LoaderBindScopedImport(&context, "guest", nullptr, LoaderImportFunction, &value, &size) == LoaderBindError);
    assert(LoaderBindScopedImport(&context, "guest", &audio, LoaderImportFunction, nullptr, &size) == LoaderBindError);
    assert(LoaderBindScopedImport(&context, "guest", &audio, LoaderImportFunction, &value, nullptr) == LoaderBindError);
    assert(legacy_calls == 0);
}
''')


if __name__ == "__main__":
    unittest.main()
