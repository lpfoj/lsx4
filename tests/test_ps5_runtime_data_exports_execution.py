"""Owned PS5 data exports have explicit object kind, provider and version."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
from tests.test_ps5_scoped_runtime_binding_execution import included_header

ROOT = Path(__file__).resolve().parents[1]


class Ps5RuntimeDataExports(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_exact_runtime_owned_objects_and_negative_scopes(self):
        self.execute(included_header("runtime_data_exports.h") + '\n' +
                     included_header("scoped_import_policy.h") + r'''
#include <cassert>
using namespace Funnel::Ps5Desktop;
using namespace Lsx4::Ps5Desktop;
int main() {
 std::vector<LoadedSymbol> exports;
 for(auto owned : {LoadedSymbol{"f7uOxY9mM1U",0x1000,16},
                   LoadedSymbol{"djxxOmW6-aw",0x1020,8},
                   LoadedSymbol{"P330P3dFF68",0x1300,4},
                   LoadedSymbol{"ZT4ODD2Ts9o",0x1304,4}}) {
  assert(AppendScopedRuntimeDataExport(exports,owned));
  auto bad=owned;bad.address=0;assert(!AppendScopedRuntimeDataExport(exports,bad));
  bad=owned;bad.address=UINT64_MAX-1;assert(!AppendScopedRuntimeDataExport(exports,bad));
  bad=owned;++bad.size;assert(!AppendScopedRuntimeDataExport(exports,bad));
 }
 assert(exports.size()==7); // kernel2 + libc1 + internal4 exact alias combinations
 for(const auto& item : exports) {
  assert(item.kind==LoaderImportData);
  auto found=FindScopedGuestExport(exports,item.name,item.scope,LoaderImportData|LoaderImportRebind);
  assert(found.status==ScopedExportStatus::Found && found.symbol->address==item.address);
  auto wrong=item.scope;wrong.module="unknown";
  assert(FindScopedGuestExport(exports,item.name,wrong,LoaderImportData).status==ScopedExportStatus::Missing);
  wrong=item.scope;++wrong.module_version;
  assert(FindScopedGuestExport(exports,item.name,wrong,LoaderImportData).status==ScopedExportStatus::Missing);
  wrong=item.scope;++wrong.library_version;
  assert(FindScopedGuestExport(exports,item.name,wrong,LoaderImportData).status==ScopedExportStatus::Missing);
  for(auto kind:{LoaderImportFunction,LoaderImportTls})
   assert(FindScopedGuestExport(exports,item.name,item.scope,kind).status==ScopedExportStatus::Missing);
 }
 assert(!AppendScopedRuntimeDataExport(exports,{"unknown",0x2000,8}));
}
''')

    def test_only_slab_objects_enter_runtime_registry_before_guest_exports(self):
        runtime = (ROOT / "src/executor/ps5_desktop/runtime_api.cpp").read_text(encoding="utf-8")
        snapshot = execution.block(runtime, "LoaderBindingContext SnapshotLoaderContext(")
        owned = execution.block(snapshot, "if (g_runtime.hle_data != nullptr)")
        self.assertIn("if (context.scoped_imports)", owned)
        self.assertIn("AppendScopedRuntimeDataExport", owned)
        self.assertEqual(snapshot.count("AppendScopedRuntimeDataExport"), 1)
        self.assertLess(snapshot.index("AppendScopedRuntimeDataExport"),
                        snapshot.index("for (const auto& program : g_runtime.programs)"))
        reference = ROOT / "third_party/gen5_shader_translator/src/libs"
        if reference.is_dir():
            kernel = (reference / "libKernel.cpp").read_text(encoding="utf-8")
            libc = (reference / "libC.cpp").read_text(encoding="utf-8")
            for nid in ("f7uOxY9mM1U", "djxxOmW6-aw"):
                self.assertIn('LIB_OBJECT("' + nid + '"', kernel)
            for nid in ("P330P3dFF68", "ZT4ODD2Ts9o"):
                self.assertIn('LIB_OBJECT("' + nid + '"', libc)
            self.assertIn('LIB_VERSION("libc", 1, "libc", 1, 1)', libc)
            self.assertIn('LIB_VERSION("LibcInternal", 1, "LibcInternal", 1, 1)', libc)


if __name__ == "__main__":
    unittest.main()
