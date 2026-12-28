"""Exercise PS5 quarantine publication between fast checks and locked admission."""
from pathlib import Path
import unittest

from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5QuarantinePublication(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_locked_admission_commit_and_sticky_diagnostic(self):
        runtime = (ROOT / "src/executor/ps5_desktop/runtime_api.cpp").read_text(encoding="utf-8")
        snippets = []
        for name in ("start_module", "stop_module", "launch_eboot"):
            function = execution.block(runtime, 'extern "C" int executor_lsx4_ps5_runtime_' + name + '(')
            early = execution.block(function, "if (g_runtime.rebind_poisoned.load(")
            lock = function.index("const std::lock_guard lock{g_runtime.mutex};")
            lookup = function.index("const auto ", lock)


            locked_gate = function[lock:lookup]
            self.assertIn("rebind_poisoned.load", locked_gate)
            snippets.append(f"int Admit_{name}(Lsx4Ps5GuestResult* result) {{\n" +
                            early + "\n{\n" + locked_gate + "\n}\nreturn 123;\n}")
            if name != "launch_eboot":
                mutation = function.index("module->started =")
                lock_start = function.rfind("    {", 0, function.rfind("const std::lock_guard", 0, mutation))
                commit = execution.block(function[lock_start:], "{")
                self.assertIn("rebind_poisoned.load", commit)
                snippets.append(f"int Commit_{name}(Lsx4Ps5GuestResult* result) {{\n" +
                                "const uint64_t module_handle=7;\n" + commit + "\nreturn 123;\n}")
        status = execution.block(runtime, "void SetRuntimeStatus(std::string status) {")
        self.execute('#include "' + (ROOT / "src/executor/ps5_desktop/runtime_api.h").as_posix() + '"\n' + r'''
#include <algorithm>
#include <atomic>
#include <cassert>
#include <mutex>
#include <string>
#include <vector>
std::atomic<bool>* poison = nullptr;
bool publish_on_lock = false;
struct Mutex {
    bool held = false;
    void lock() {
        assert(!held); held=true;
        // A competing rebinder completed while this API was waiting for lock.
        if (publish_on_lock) poison->store(true, std::memory_order_release);
    }
    void unlock() { assert(held); held=false; }
};
struct LoadedProgram { uint64_t handle=7; bool module=true, started=false; };
struct Runtime {
    Mutex mutex;
    std::atomic<bool> rebind_poisoned{};
    std::vector<LoadedProgram> programs{LoadedProgram{}};
    std::string status;
} g_runtime;
''' + '\n'.join(snippets) + '\n' + status + r'''
int main() {
    poison=&g_runtime.rebind_poisoned;
    Lsx4Ps5GuestResult result;
    for (auto admit : {Admit_start_module, Admit_stop_module, Admit_launch_eboot}) {
        g_runtime.rebind_poisoned=false; publish_on_lock=false;
        assert(admit(&result)==123);
        publish_on_lock=true;
        assert(admit(&result)==LSX4_PS5_EXECUTE_INTERNAL_ERROR);
        assert(result.status==LSX4_PS5_EXECUTE_INTERNAL_ERROR && !g_runtime.mutex.held);
    }
    for (auto commit : {Commit_start_module, Commit_stop_module}) {
        for (bool initial : {false,true}) {
            g_runtime.programs[0].started=initial;
            g_runtime.rebind_poisoned=false; publish_on_lock=true;
            assert(commit(&result)==LSX4_PS5_EXECUTE_INTERNAL_ERROR);
            assert(g_runtime.programs[0].started==initial);
        }
    }
    publish_on_lock=false; g_runtime.rebind_poisoned=false;
    assert(Commit_start_module(&result)==123 && g_runtime.programs[0].started);
    assert(Commit_stop_module(&result)==123 && !g_runtime.programs[0].started);
    SetRuntimeStatus("healthy"); assert(g_runtime.status=="healthy");
    g_runtime.status="mapping failed; full reset required";
    publish_on_lock=true;
    SetRuntimeStatus("PS5 module initialized");
    assert(g_runtime.status=="mapping failed; full reset required");
    SetRuntimeStatus("secondary error");
    assert(g_runtime.status=="mapping failed; full reset required");
    // Only a completed reset may clear the quarantine flag.
    publish_on_lock=false; g_runtime.rebind_poisoned=false;
    SetRuntimeStatus("new session"); assert(g_runtime.status=="new session");
}
''')


if __name__ == "__main__":
    unittest.main()
