"""Execute the exact PS5 provider allowlist; never approximate libSce by prefix."""
from pathlib import Path
import re
import importlib.util
import tarfile
import subprocess
import unittest

from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / "src/executor/ps5_desktop/hle_provider_registry.h"
RUNTIME = ROOT / "src/executor/ps5_desktop/runtime_api.cpp"


def rows():
    return re.findall(r'\{"([^"\n]+)", Ps5HleProvider::(\w+)\}',
                      HEADER.read_text(encoding="utf-8"))


class Ps5HleProviderRegistry(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_exact_scope_version_kind_and_all_catalog_entries(self):

        header = HEADER.read_text(encoding="utf-8").replace(
            '"ps5_desktop/nextgen_loader.h"',
            '"' + (ROOT / "funnel-arm/src/ps5_desktop/nextgen_loader.h").as_posix() + '"')
        self.execute(header + r'''
#include <cassert>
#include <iterator>
using namespace Lsx4::Ps5Desktop;
using namespace Funnel::Ps5Desktop;
int main() {
    assert(std::size(KnownPs5HleProviderImports) == 342);
    for (const auto& entry : KnownPs5HleProviderImports) {
        bool found = false;
        for (const auto& p : KnownPs5HleProviders) {
            if (p.provider != entry.provider) continue;
            found = true;
            LoaderSymbolScope s{std::string(p.module), std::string(p.library),
                                p.module_version, p.library_version};
            assert(IsKnownPs5HleProviderImport(entry.nid, s, LoaderImportFunction));
            assert(IsKnownPs5HleProviderImport(entry.nid, s,
                LoaderImportFunction | LoaderImportWeak | LoaderImportRebind));
            for (auto bad : {0u, uint32_t(LoaderImportData), uint32_t(LoaderImportTls),
                             uint32_t(LoaderImportFunction | LoaderImportData),
                             uint32_t(LoaderImportFunction | LoaderImportTls),
                             uint32_t(LoaderImportFunction | (1u << 31))}) {
                assert(!IsKnownPs5HleProviderImport(entry.nid, s, bad));
            }
            auto changed = s;
            changed.module_version = 0x0100;
            assert(!IsKnownPs5HleProviderImport(entry.nid, changed, LoaderImportFunction));
            changed = s; changed.module_version = 0x0102;
            assert(!IsKnownPs5HleProviderImport(entry.nid, changed, LoaderImportFunction));
            changed = s; ++changed.library_version;
            assert(!IsKnownPs5HleProviderImport(entry.nid, changed, LoaderImportFunction));
            changed = s; changed.module += "Unknown";
            assert(!IsKnownPs5HleProviderImport(entry.nid, changed, LoaderImportFunction));
            changed = s; changed.library += "2";
            assert(!IsKnownPs5HleProviderImport(entry.nid, changed, LoaderImportFunction));
            changed = s; changed.module.clear();
            assert(!IsKnownPs5HleProviderImport(entry.nid, changed, LoaderImportFunction));
            changed = s; changed.library.clear();
            assert(!IsKnownPs5HleProviderImport(entry.nid, changed, LoaderImportFunction));
            assert(!IsKnownPs5HleProviderImport("unknownNid", s, LoaderImportFunction));
            assert(!IsKnownPs5HleProviderImport(std::string(entry.nid)+"#A#A", s, LoaderImportFunction));
            if (!p.module_alias.empty()) s.module = p.module_alias;
            if (!p.library_alias.empty()) s.library = p.library_alias;
            assert(IsKnownPs5HleProviderImport(entry.nid, s, LoaderImportFunction));
        }
        assert(found);
    }
    LoaderSymbolScope kernel{"libkernel", "libkernel", 0x0101, 1};
    LoaderSymbolScope audio{"libSceAudioOut", "libSceAudioOut", 0x0101, 1};
    assert(IsKnownPs5HleProviderImport("188x57JYp0g", kernel, LoaderImportFunction));
    assert(IsKnownPs5HleProviderImport("NcaWUxfMNIQ", kernel, LoaderImportFunction));
    assert(IsKnownPs5HleProviderImport("jh+8XiK4LeE", kernel, LoaderImportFunction));
    assert(!IsKnownPs5HleProviderImport("NcaWUxfMNIQ", audio, LoaderImportFunction));
    assert(IsKnownPs5HleProviderImport("s1--uE9mBFw", audio, LoaderImportFunction));
    assert(!IsKnownPs5HleProviderImport("188x57JYp0g", audio, LoaderImportFunction));
    assert(!IsKnownPs5HleProviderImport("s1--uE9mBFw", kernel, LoaderImportFunction));
    audio.library = "libSceAudioOut2"; // same module is insufficient
    assert(!IsKnownPs5HleProviderImport("s1--uE9mBFw", audio, LoaderImportFunction));
    LoaderSymbolScope posix{"libkernel", "Posix", 0x0101, 1};
    assert(IsKnownPs5HleProviderImport("OxhIB8LB-PQ", posix, LoaderImportFunction));
    posix.module = "Posix";
    assert(!IsKnownPs5HleProviderImport("OxhIB8LB-PQ", posix, LoaderImportFunction));
    assert(!IsKnownPs5HleProviderImport("188x57JYp0g", {}, LoaderImportFunction));
    LoaderSymbolScope agc{"libSceAgc", "libSceAgc", 0x0101, 1};
    LoaderSymbolScope driver{"libSceAgcDriver", "libSceAgcDriver", 0x0101, 1};
    assert(IsKnownPs5HleProviderImport("23LRUSvYu1M", agc, LoaderImportFunction));
    assert(IsKnownPs5HleProviderImport("dbOlWdppb4o", agc, LoaderImportFunction));
    assert(!IsKnownPs5HleProviderImport("dbOlWdppb4o", driver, LoaderImportFunction));
    assert(IsKnownPs5HleProviderImport("UglJIZjGssM", driver, LoaderImportFunction));
    assert(!IsKnownPs5HleProviderImport("23LRUSvYu1M", driver, LoaderImportFunction));
    assert(!IsKnownPs5HleProviderImport("UglJIZjGssM", agc, LoaderImportFunction));
    for (auto crossed : {LoaderSymbolScope{"Graphics5", "libSceAgc", 0x0101, 1},
                         LoaderSymbolScope{"libSceAgc", "Graphics5", 0x0101, 1},
                         LoaderSymbolScope{"libSceAgc", "libSceAgcDriver", 0x0101, 1},
                         LoaderSymbolScope{"Agc", "Agc", 0x0101, 1}}) {
        assert(!IsKnownPs5HleProviderImport("23LRUSvYu1M", crossed, LoaderImportFunction));
    }
}
''')

    def test_local_agc_imports_witness_every_admitted_nid(self):

        archive = ROOT.parent / "_ps5_transfer/PPSA02929.games.tar"
        audit_path = ROOT.parent / "tlou-gold-vivo-20261006/ps5_archive_import_audit.py"
        if not archive.is_file() or not audit_path.is_file():
            self.skipTest("optional local PS5 import evidence absent")
        spec = importlib.util.spec_from_file_location("ps5_import_evidence", audit_path)
        audit = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(audit)
        with tarfile.open(archive, "r:*") as source:
            member = next(m for m in source if m.isfile() and m.name.endswith("/eboot.bin"))
            self.assertLess(member.size, 256 * 1024 * 1024)
            with source.extractfile(member) as stream:
                imports = audit.audit_elf(stream.read(member.size))
        witnessed = {(i["nid"], i["module"], i["library"], i["module_version"],
                      i["library_version"], i["kind"]) for i in imports}
        checked = 0
        for nid, provider in rows():
            if provider not in {"Graphics5", "Graphics5Driver"}:
                continue
            if nid in {"whb1RL7K4Ss", "nCUgItdN2ms", "fRG-JOH5+sI",
                       "nNlUtdDDvZ0", "dbOlWdppb4o", "-RnpfpxIhec"}:


                continue
            name = "libSceAgc" if provider == "Graphics5" else "libSceAgcDriver"
            self.assertIn((nid, name, name, 0x0101, 1, 2), witnessed)
            checked += 1
        self.assertEqual(checked, 52)

    def test_catalog_references_actual_builtin_dispatch_not_string_literals(self):
        dispatch = execution.block(RUNTIME.read_text(encoding="utf-8"),
                                   "bool TryInvokeBuiltinHle(")
        dispatched = set(re.findall(r'symbol\s*==\s*"([^"\n]+)"', dispatch))
        entries = rows()
        self.assertEqual(len(entries), 342)
        self.assertEqual(len(entries), len(set(entries)))
        font_text = (ROOT/'src/executor/ps5_desktop/font_runtime.inl').read_text(encoding='utf-8')
        self.assertIn('TryGuestFontOperation(symbol, request, result)', dispatch)
        font_nids = set(re.findall(r'"([A-Za-z0-9+\-]{11})"', execution.block(font_text, 'constexpr std::string_view Ps5FontNids[] =')))
        rwlock_text = (ROOT/'src/executor/ps5_desktop/rwlock_runtime.inl').read_text(encoding='utf-8')
        self.assertIn('TryGuestRwlockOperation(symbol, request, result)', dispatch)
        rwlock_nids = set(re.findall(r'symbol\s*==\s*"([^"\n]+)"',
            execution.block(rwlock_text, 'bool TryGuestRwlockOperation(')))
        keys_text = (ROOT/'src/executor/ps5_desktop/pthread_keys_runtime.inl').read_text(encoding='utf-8')
        self.assertIn('TryGuestPthreadKeyOperation(symbol, request, result)', dispatch)
        key_nids = set(re.findall(r'symbol\s*==\s*"([^"\n]+)"',
            execution.block(keys_text, 'bool TryGuestPthreadKeyOperation(')))
        sem_text = (ROOT/'src/executor/ps5_desktop/posix_semaphore_runtime.inl').read_text(encoding='utf-8')
        self.assertIn('TryGuestPosixSemaphoreOperation(symbol, request, result)', dispatch)
        sem_nids = set(re.findall(r'symbol\s*==\s*"([^"\n]+)"',
            execution.block(sem_text, 'bool TryGuestPosixSemaphoreOperation(')))
        audio2_text = (ROOT/'src/executor/ps5_desktop/audio_out2_runtime.inl').read_text(encoding='utf-8')
        self.assertIn('TryGuestAudioOut2Operation(symbol, request, result)', dispatch)
        audio2_nids = set(re.findall(r'symbol\s*==\s*"([^"\n]+)"',
            execution.block(audio2_text, 'bool TryGuestAudioOut2Operation(')))
        self.assertFalse({nid for nid, _ in entries} - dispatched - font_nids - rwlock_nids - key_nids - sem_nids - audio2_nids)
        self.assertEqual({p for _, p in entries}, {
            "Kernel", "Posix", "Fiber", "UserService", "AudioOut",
            "Graphics5", "Graphics5Driver", "VideoOut", "LibcInternal", "Libc", "Pad", "Ampr", "Font", "FontFt", "AudioOut2"})

    def test_astro_acb_dma_exact_import_scope(self):


        binary = Path('F:/lsx4-astro-diagnostics-20261010/astro-control-nonrt-01007.bin')
        audit_path = ROOT.parent/'tlou-gold-vivo-20261006/ps5_archive_import_audit.py'
        if not binary.is_file() or not audit_path.is_file():
            self.skipTest('optional local Astro import evidence absent')
        self.assertLess(binary.stat().st_size, 256 * 1024 * 1024)
        spec = importlib.util.spec_from_file_location('astro_import_evidence', audit_path)
        audit = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(audit)
        imports = audit.audit_elf(binary.read_bytes())
        witnesses = {(i['nid'], i['module'], i['library'], i['module_version'],
                      i['library_version'], i['kind']) for i in imports}
        self.assertIn(('-RnpfpxIhec', 'libSceAgc', 'libSceAgc', 0x0101, 1, 2), witnesses)

    def test_local_primary_reference_provider_membership(self):

        upstream = ROOT / "third_party/gen5_shader_translator/src/libs"
        if not upstream.is_dir():
            self.skipTest("optional pinned HLE reference checkout absent")
        kernel = (upstream / "libKernel.cpp").read_text(encoding="utf-8")
        scopes = {
            "Font": (upstream / "libFont.cpp").read_text(encoding="utf-8"),
            "FontFt": (upstream / "libFontFt.cpp").read_text(encoding="utf-8"),
            "Ampr": subprocess.check_output(["git", "-C", str(upstream.parents[1]),
                "show", "5a8808086a9815b67d4822cd20cf1e8a7a05f002:src/libs/libAmpr.cpp"],
                text=True, encoding="utf-8"),
            "Pad": subprocess.check_output(["git", "-C", str(upstream.parents[1]),
                "show", "5a8808086a9815b67d4822cd20cf1e8a7a05f002:src/libs/libPad.cpp"],
                text=True, encoding="utf-8"),
            "LibcInternal": execution.block(
                (upstream / "libC.cpp").read_text(encoding="utf-8"),
                "namespace LibcInternal {"),
            "Kernel": "\n".join(execution.block(kernel, "LIB_DEFINE(" + name + ") {")
                                  for name in (
                                      "InitLibKernel_1_FS", "InitLibKernel_1_Mem",
                                      "InitLibKernel_1_Equeue", "InitLibKernel_1_EventFlag",
                                      "InitLibKernel_1_Semaphore", "InitLibKernel_1_Pthread",
                                      "InitLibKernel_1")),
            "Posix": execution.block(kernel, "LIB_DEFINE(InitLibKernel_1_Posix) {"),
            "Fiber": execution.block(kernel, "LIB_DEFINE(InitFiber_1) {"),
            "UserService": (upstream / "libUserService.cpp").read_text(encoding="utf-8"),
            "AudioOut": execution.block(
                (upstream / "libAudio.cpp").read_text(encoding="utf-8"),
                "namespace LibAudioOut {"),
            "AudioOut2": execution.block(
                (upstream / "libAudio.cpp").read_text(encoding="utf-8"),
                "namespace LibAudioOut2 {"),
            "Graphics5": execution.block(
                (upstream / "libGraphicsDriver.cpp").read_text(encoding="utf-8"),
                "namespace LibGen5 {"),
            "Graphics5Driver": execution.block(
                (upstream / "libGraphicsDriver.cpp").read_text(encoding="utf-8"),
                "namespace LibGen5Driver {"),
            "VideoOut": (upstream / "libVideoOut.cpp").read_text(encoding="utf-8"),
        }
        scopes["Graphics5"] += subprocess.check_output(["git", "-C", str(upstream.parents[1]),
            "show", "5a8808086a9815b67d4822cd20cf1e8a7a05f002:src/libs/libAgcDriver.cpp"],
            text=True, encoding="utf-8")
        for nid, provider in rows():
            if provider == "Libc":
                stdio_nids = {"xeYO4u7uyJ0", "rQFVBXp-Cxg", "Qazy8LmXTvw",
                    "uodLYyUip20", "lbB+UlZqVG0", "KdP-nULpuGw", "LxcEU+ICu8U",
                    "AHxyhN96dy4", "St9nbxSoezk", "AEuF3F2f8TA", "8Q60JLJ6Rv4",
                    "-LFO7jhD5CE", "MpxhMh8QFro", "MUjC4lbHrK4"}
                if nid in stdio_nids:



                    aerolib = (ROOT / 'funnel-arm/src/core/aerolib/aerolib.inl').read_text(encoding='utf-8')
                    self.assertRegex(aerolib, rf'STUB\("{re.escape(nid)}", \w+\)')
                    continue


                self.assertIn(nid, {"aesyjrHVWy4", "Ovb2dSJOAuE"})
                provider = "LibcInternal"
            with self.subTest(nid=nid, provider=provider):
                self.assertIn(nid, re.findall(r'LIB_FUNC\("([^"\n]+)"', scopes[provider]))
        self.assertIn('LIB_VERSION("libkernel", 1, "libkernel", 1, 1)', kernel)
        self.assertIn('LIB_VERSION("Posix", 1, "libkernel", 1, 1)', kernel)
        self.assertIn('LIB_USING(Fiber)', scopes["Fiber"])
        for provider in ("UserService", "AudioOut", "Graphics5", "Graphics5Driver", "VideoOut"):
            self.assertIn(f'LIB_VERSION("{provider}", 1, "{provider}", 1, 1)', scopes[provider])


if __name__ == "__main__":
    unittest.main()
