"""Real bounded escape-ledger execution; no Vulkan/fence/guest completion doubles."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support

BASE = Path(__file__).resolve().parents[1] / 'src/executor/ps5_desktop'


class SparseHostExposure(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def fixture(self):
        return '#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + (
            BASE / 'gen5_private_output_mappings.h').as_posix() + '"\n' + r'''
#include <cassert>
#include <limits>
#include <new>
#include <cstdlib>
using M=Lsx4::Ps5Desktop::Gen5PrivateOutputMappings;
constexpr uint64_t A=0x100000000ull, N=64ull*1024*1024;
// The same regression compiles against the old production header: it must fail
// because the old 129th escape excludes the WHOLE allocation, not missing API.
template<class T> void select(T& m) {
 if constexpr(requires {m.ConfigureSparseExposure(true);})
  assert(m.ConfigureSparseExposure(true));
}
'''

    def test_pressure_never_discards_escaped_bytes_or_disables_unrelated_heap_tail(self):
        self.execute(self.fixture() + r'''
int main(){M m;select(m);assert(m.AddNewPrivate(A,N,7,4096));
 for(unsigned i=0;i<4096;++i)assert(m.Expose(A+i*64,8));
 // The actual old whole-owner fallback rejects this completely disjoint image.
 assert(m.Find(A+N-65536,65536,7));
 for(unsigned i=0;i<4096;++i){assert(!m.Find(A+i*64,8,7));
  assert(!m.Find(A+i*64+7,1,7));}
 auto pin=m.Find(A+N-65536,65536,7);assert(pin&&pin->admitted);
 assert(pin->exposed.size()<=128);
 assert(m.Stats().gap_coalescences>0&&!m.Stats().disabled_owners);
 for(size_t i=1;i<pin->exposed.size();++i)
  assert(pin->exposed[i-1].first+pin->exposed[i-1].second<pin->exposed[i].first);
}
''')

    def test_adversarial_order_overlap_and_gap_compression_are_conservative(self):
        self.execute(self.fixture() + r'''
int main(){M m;select(m);assert(m.AddNewPrivate(A,N,11,4096));
 std::vector<std::pair<uint64_t,uint64_t>> truth;
 uint64_t state=0x123456789;
 for(unsigned i=0;i<2048;++i){state=state*6364136223846793005ull+1;
  auto offset=(state>>16)%(N/2-8192);auto bytes=1+(state%8192);
  assert(m.Expose(A+offset,bytes));truth.push_back({A+offset,bytes});
  if(i%127==0)for(auto [address,count]:truth){
   assert(!m.Find(address,1,11));assert(!m.Find(address+count-1,1,11));}
 }
 for(auto [address,count]:truth){assert(!m.Find(address,count,11));
  assert(!m.Find(address+count-1,1,11));}
 auto untouched=m.Find(A+N-4096,4096,11);assert(untouched&&untouched->exposed.size()<=128);
 assert(!m.Expose(UINT64_MAX-3,8));assert(!m.Expose(A,0));
 assert(m.Find(A+N-4096,4096,11));
}
''')

    def test_default_legacy_overflow_and_owner_mutation_remain_fail_closed(self):
        self.execute(self.fixture() + r'''
int main(){M old;assert(old.AddNewPrivate(A,N,7,4096));
 for(unsigned i=0;i<129;++i)assert(old.Expose(A+i*64,8));
 assert(!old.Find(A+N-4096,4096,7));
 M m;select(m);assert(m.AddNewPrivate(A,N,7,4096));
 auto pin=m.Find(A+N-4096,4096,7);assert(pin);auto physical=pin->view.physical_owner;
 for(unsigned i=0;i<1024;++i)assert(m.Expose(A+i*64,8));
 assert(m.Find(A+N-4096,4096,7));assert(!m.Find(A+N-4096,4096,8));
 assert(m.Exclude(A+4096,1));assert(!pin->admitted&&!m.Find(A+N-4096,4096,7));
 m.Erase(A,1);assert(m.AddNewPrivate(A,N,8,4096));
 assert(m.Find(A+N-4096,4096,8)->view.physical_owner!=physical);
 assert(!m.Find(A+N-4096,4096,7));m.ExcludeAll();assert(!m.Find(A,4096,8));
}
''')

    def test_exposure_touching_edges_never_wraps_or_leaks_to_neighbor_owner(self):
        self.execute(self.fixture() + r'''
int main(){M m;select(m);assert(m.AddNewPrivate(A,N,7,4096));
 assert(m.AddNewPrivate(A+N,N,8,4096));
 assert(m.Expose(A+N-4,8));assert(!m.Find(A+N-4,4,7));
 assert(!m.Find(A+N,4,8));assert(m.Find(A+N+4096,4096,8));
 for(unsigned i=0;i<130;++i)assert(m.Expose(A+i*4096,1));
 assert(m.Find(A+N+4096,4096,8));assert(!m.Expose(A-4096,4096));
 assert(m.Find(A+N-8192,4096,7));
}
''')

    def test_actual_hle_exposures_still_observe_every_escaped_span(self):
        from tests import test_ps5_local_guest_access_execution as local
        self.execute(local.LocalGuestAccess().fixture() + r'''
int main(){assert(g_ps5_output_mappings.ConfigureSparseExposure(true));start();
 std::lock_guard lock{g_runtime.mutex};
 for(unsigned i=0;i<192;++i){assert(HasAccessLocked(base+i*64,8,1));
  assert(!pin(base+i*64,8));}
 assert(g_ps5_gpu_outputs.observations==192);assert(pin(base+49152,4096));
 assert(g_ps5_output_mappings.Stats().gap_coalescences>0);
 assert(!g_ps5_output_mappings.ConfigureSparseExposure(false));
 assert(g_ps5_output_mappings.SparseExposureEnabled());
 assert(g_ps5_immutable_pages.Disable());
}
''')

    def test_allocation_failure_and_session_reset_keep_safe_fallback(self):
        self.execute(self.fixture() + r'''
bool fail_alloc{};
void* operator new(std::size_t bytes){if(fail_alloc)throw std::bad_alloc();
 if(auto*p=std::malloc(bytes))return p;throw std::bad_alloc();}
void operator delete(void*p)noexcept{std::free(p);}
void operator delete(void*p,std::size_t)noexcept{std::free(p);}
int main(){M m;select(m);assert(m.AddNewPrivate(A,N,7,4096));
 auto pin=m.Find(A+N-4096,4096,7);assert(pin);
 fail_alloc=true;assert(m.Expose(A,8));fail_alloc=false;
 assert(!pin->admitted&&!m.Find(A+N-4096,4096,7));
 assert(m.Stats().disabled_owners==1);assert(!m.ConfigureSparseExposure(false));
 m.ClearAfterQuiescence();assert(!m.SparseExposureEnabled());
 assert(!m.Stats().gap_coalescences&&!m.Stats().disabled_owners);
 assert(m.ConfigureSparseExposure(true));assert(m.AddNewPrivate(A,N,8,4096));
 assert(m.Find(A+N-4096,4096,8)->view.physical_owner!=pin->view.physical_owner);
}
''')

    def test_restart_only_scoped_runtime_wiring_and_no_ps4_header(self):
        source = (BASE / 'runtime_api.cpp').read_text()
        start = support.block(source, 'bool EnsurePs5FexActive(')
        self.assertIn('Ps5TitleScopedDiagnosticEnabled(\n                "diag-ps5-sparse-host-exposure-scoped")', start)
        self.assertLess(start.index('ConfigureSparseExposure(sparse_exposure)'),
                        start.index('g_ps5_gpu_outputs.Start('))
        self.assertIn('#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)', start)
        expose = support.block(source, 'bool Ps5OutputBeforeHostExposureLocked(')
        self.assertIn('g_ps5_output_mappings.Expose(address, bytes)', expose)
        self.assertIn('g_ps5_gpu_outputs.ObserveVirtual(address, bytes)', expose)
        header = (BASE / 'gen5_private_output_mappings.h').as_posix()
        self.execute('#include "' + header + '"\nint main(){}\n')

    def test_repeated_real_escape_keeps_one_bounded_cover_and_no_new_allocations(self):
        self.execute(self.fixture() + r'''
bool forbid_alloc{};
void* operator new(std::size_t bytes){if(forbid_alloc)throw std::bad_alloc();
 if(auto*p=std::malloc(bytes))return p;throw std::bad_alloc();}
void operator delete(void*p)noexcept{std::free(p);}
void operator delete(void*p,std::size_t)noexcept{std::free(p);}
int main(){M m;select(m);assert(m.AddNewPrivate(A,N,7,4096));
 for(unsigned i=0;i<1024;++i)assert(m.Expose(A+i*64,8));
 auto pin=m.Find(A+N-4096,4096,7);assert(pin);auto intervals=pin->exposed;
 const auto coalescences=m.Stats().gap_coalescences;forbid_alloc=true;
 for(unsigned repeat=0;repeat<200000;++repeat){auto address=A+(repeat%1024)*64;
  assert(m.Expose(address,8));assert(!m.Find(address,8,7));}
 forbid_alloc=false;assert(pin->exposed==intervals&&m.Stats().gap_coalescences==coalescences);
 assert(!m.Stats().disabled_owners&&m.Find(A+N-4096,4096,7));
}
''')

    def test_actual_ps4_android_runtime_tokens_equal_installed_source(self):
        prior=BASE.parents[3]/'tlou-gold-vivo-20261006/native-candidates/sons-final-owner-flow-r3-20261018/source-frozen/src/executor/ps5_desktop/runtime_api.cpp'
        self.assertTrue(prior.exists(), 'Exact installed source control required')
        compiler,env,msvc=support.compiler_command()
        controls=[]
        with tempfile.TemporaryDirectory(prefix='lsx4-sparse-ps4-token-') as directory:
            cpp=Path(directory)/'control.cpp'
            for path in (prior,BASE/'runtime_api.cpp'):
                source=path.read_text()
                functions='\n'.join(support.block(source,name) for name in (
                    'bool EnsurePs5FexActive(', 'bool TryAgcDriverSubmitDcb('))



                self.assertEqual(functions.count('__LINE__'),
                                 functions.count('submit_trace.Fail(__LINE__, offset)'))
                cpp.write_text('#define __ANDROID__ 1\n'+functions.replace('__LINE__','1'))
                args=['/EP',str(cpp)] if msvc else ['-E','-P',str(cpp)]
                result=subprocess.run(compiler+args,cwd=directory,env=env,capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                controls.append(re.findall(r'\w+|[^\s]',result.stdout))
        self.assertEqual(controls[0],controls[1], 'PS4 Android function behavior changed')


if __name__ == '__main__':
    unittest.main()
