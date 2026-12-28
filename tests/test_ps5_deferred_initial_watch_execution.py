"""Delay only first input protection; escaped and written pages stay terminal."""
import unittest
import hashlib
import json
from pathlib import Path
from tests import test_ps5_amm_immutable_page_watch_execution as base


class DeferredInitialWatch(unittest.TestCase):
    execute = base.ImmutablePhysicalPages.execute

    def prefix(self):
        return base.PREAMBLE.replace(
            'Model::Protect,&m));}', 'Model::Protect,&m,false));}')

    def test_warmup_always_compares_and_never_arms_then_first_protection_certifies(self):
        self.execute(self.prefix() + r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
 assert(!w.InitialArmingAllowed());unsigned copies{};
 auto exact=[&](uint64_t a,std::span<const uint8_t> e){++copies;return !memcmp((void*)a,e.data(),e.size());};
 assert(w.CompareRegions(base,expected(),p,exact,true)==true);
 assert(!p.session&&m.calls==0&&copies==1);
 data[17]=7;assert(w.CompareRegions(base,expected(),p,exact,true)==false);
 source[17]=7;assert(w.CompareRegions(base,expected(),p,exact,true)==true);
 assert(!p.session&&m.calls==0&&copies==3);
 w.AllowInitialArming();assert(w.InitialArmingAllowed());
 assert(w.CompareRegions(base,expected(),p,exact,true)==true);
 assert(p.cpu_all_protected&&m.calls==2&&copies==4);
 for(int i=0;i<100;++i)assert(w.CompareRegions(base,expected(),p,exact,true)==true);
 assert(copies==4&&w.region_stats.clean_epoch_hits==100);
 assert(w.Disable());}
''')

    def test_unknown_escaped_writer_and_remapped_alias_never_become_clean(self):
        self.execute(self.prefix() + r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p,q;
 assert(w.ExposeVirtual(base,4096)); // Includes never-protected pages.
 w.AllowInitialArming();assert(!w.Compare(base,expected(),p).has_value());
 assert(!m.calls);assert(w.Compare(base+4096,expected(),q)==true);
 assert(w.BeforeNewAlias(4096,4096));views(w);auto calls=m.calls;
 assert(!w.Compare(base+4096,expected(),q).has_value());
 w.AllowInitialArming();assert(!w.Compare(base,expected(),p).has_value());
 assert(!w.Compare(base+4096,expected(),q).has_value());assert(m.calls==calls);
 assert(w.Disable());}
''')

    def test_later_guest_fault_is_one_shot_even_after_repeated_open_calls(self):
        self.execute(self.prefix() + r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
 assert(!w.Compare(base,expected(),p).has_value()&&!m.calls);
 w.AllowInitialArming();assert(w.Compare(base,expected(),p)==true);
 assert(w.HandleWriteFault(base));auto calls=m.calls;data[9]=3;
 w.AllowInitialArming();assert(!w.Compare(base,expected(),p).has_value());
 data[9]=0;assert(!w.Compare(base,expected(),p).has_value()&&m.calls==calls);
 assert(w.Disable());assert(!w.Compare(base,expected(),p).has_value());}
''')

    def test_bounded_initial_writer_does_not_create_unknown_escape(self):
        self.execute(self.prefix() + r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
 assert(w.BeforeSynchronousWriteVirtual(base,4096));data[4]=source[4]=5;
 assert(!m.calls);w.AllowInitialArming();assert(w.Compare(base,expected(),p)==true);
 assert(w.BeforeSynchronousWriteVirtual(base,4096));auto calls=m.calls;
 assert(!w.Compare(base,expected(),p).has_value()&&m.calls==calls);
 assert(w.Disable());}
''')

    def test_refusal_counters_identify_escape_execute_and_failed_protection(self):
        self.execute(base.PREAMBLE + r'''
int main(){
 {Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
  assert(w.ExposeVirtual(base,4096));assert(w.stats.initial_exclusions==1);
  assert(!w.Compare(base,expected(),p).has_value());assert(w.stats.refused_excluded==1);
  assert(!w.InitialArmingWasDeferred());assert(w.Disable());}
 {Watch w;Model m;start(w,m);
  std::array<Watch::View,2>v{{{base,16384,0,3},{base+16384,16384,0,5}}};
  assert(w.ReplaceViews(v));Gen5MemoryContentProof p;
  assert(!w.Compare(base,expected(),p).has_value());assert(w.stats.refused_execute==1);
  auto calls=m.calls;assert(!w.Compare(base,expected(),p).has_value());
  assert(w.stats.refused_dirty==1&&m.calls==calls);assert(w.Disable());}
 {Watch w;Model m;start(w,m);views(w);m.fail_at=1;Gen5MemoryContentProof p;
  assert(!w.Compare(base,expected(),p).has_value());assert(w.stats.refused_protection==1);
  assert(w.stats.refused_execute==0&&w.stats.refused_unmapped==0);assert(w.Disable());}}
''')

    def test_runtime_gate_is_title_scoped_and_does_not_reset_authority(self):
        text = (Path(__file__).resolve().parents[1] /
                'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        self.assertIn('"diag-ps5-input-watch-defer-scoped"', text)
        self.assertIn('"diag-ps5-input-watch-begin-scoped"', text)
        self.assertIn('PollInitialInputWatchGate();', text)
        gate = text.split('static void PollInitialInputWatchGate()', 1)[1].split(
            'static bool SparseShaderLookupSelected()', 1)[0]
        self.assertNotIn('Disable(', gate)
        self.assertNotIn('Enable(', gate)
        self.assertNotIn('memcpy(', gate)

    def test_runtime_ps4_tokens_equal_exact_immediate_r66_source(self):
        from tests.test_ps5_gpu_content_ps4_isolation_execution import GpuContentPs4Isolation
        root = Path(__file__).resolve().parents[1]
        current = (root / 'src/executor/ps5_desktop/runtime_api.cpp').read_bytes()
        old = current
        if b'diag-ps5-apr-local-read-scoped' in old:
            from tests.test_ps5_legacy_apr_local_read_execution import reverse_apr_runtime
            old = reverse_apr_runtime(old)
        if b'ExposureReason reason =' in old:
            from tests.test_ps5_watch_exclusion_origins_execution import reverse_runtime_origins
            old = reverse_runtime_origins(old)
        start = old.index(b'    static void PollInitialInputWatchGate() {\n')
        end = old.index(b'    static bool SparseShaderLookupSelected()', start)
        old = old[:start] + old[end:]
        new = b'    static bool ShaderDependencyBatchSelected() {\n        PollInitialInputWatchGate();\n'
        self.assertEqual(old.count(new), 1)
        old = old.replace(new, b'    static bool ShaderDependencyBatchSelected() {\n')
        new = (b'                                            &Ps5ProtectWatchedPage, nullptr,\n'
               b'                !Lsx4::Ps5Desktop::Ps5TitleScopedDiagnosticEnabled(\n'
               b'                    "diag-ps5-input-watch-defer-scoped"));')
        self.assertEqual(old.count(new), 1)
        old = old.replace(new, b'                                            &Ps5ProtectWatchedPage, nullptr);')
        record = Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-sons-r66-20261028/source-inputs-after.json')
        expected = json.loads(record.read_text())['src/executor/ps5_desktop/runtime_api.cpp']
        self.assertEqual(hashlib.sha256(old).hexdigest(), expected)
        pp = GpuContentPs4Isolation()
        self.assertEqual(pp.preprocess(old.decode()), pp.preprocess(current.decode()))
        self.assertEqual(pp.preprocess((root /
            'src/executor/ps5_desktop/amm_immutable_page_watch.h').read_text()), [])


if __name__ == '__main__':
    unittest.main()
