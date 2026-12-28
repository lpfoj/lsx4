"""Execute the real nested PS5 callback router; a FEX import must never enter Current."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5NestedBackend(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_production_router_preserves_backend_thread_and_arguments(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        router = execution.block(source, 'std::uint64_t ExecutePs5NestedGuest(')
        gateway = (ROOT / 'src/executor/dynamic_translation/runtime_gateway.h').as_posix()
        api = (ROOT / 'src/executor/ps5_desktop/runtime_api.h').as_posix()
        self.execute(f'#include "{gateway}"\n#include "{api}"\n' + r'''
#include <algorithm>
#include <atomic>
#include <cassert>
#include <stdexcept>
enum class Ps5GuestCpuBackend { Current, FexExperimental };
constexpr unsigned LSX4_FEX_HLE_GPR_ARGUMENT_COUNT = 6;
std::atomic<Ps5GuestCpuBackend> g_effective_guest_cpu_backend{};
thread_local uint32_t g_ps5_fex_bound_depth{};
thread_local uint64_t g_ps5_fex_bound_guest_thread{}, g_ps5_fex_bound_fs_base{};
unsigned current_calls{}, fex_calls{};
uint64_t current_address{}, fex_thread{}, fex_pthread{};
Lsx4::Translation::EntryRequest current_request{};
Lsx4Ps5GuestEntry fex_entry{};
bool fex_success = true;
namespace Lsx4::Translation {
uint64_t ExecuteGuest(uint64_t address, const EntryRequest& request) {
 ++current_calls; current_address=address; current_request=request; return 0x44;
}
}
bool ExecutePs5FexGuest(const Lsx4Ps5GuestEntry& entry, uint64_t thread,
 uint64_t pthread, Lsx4Ps5GuestResult& output, std::string& error) {
 ++fex_calls; fex_entry=entry; fex_thread=thread; fex_pthread=pthread;
 output.value=0x55; error="causal error"; return fex_success;
}
''' + router + r'''
int main() {
 using Lsx4::Translation::EntryRequest;
 EntryRequest r{}; r.thread_segment_origin=0x123000;
 for (unsigned i=0;i<8;++i) r.arguments[i]=0x100+i;
 // Current retains its original full entry contract, even shapes FEX rejects.
 r.argument_count=8; r.stack_argument_mode=2; r.permit_return_sentinel=false;
 r.supplied_stack_base=0x1000; r.supplied_stack_bytes=0x2000;
 assert(ExecutePs5NestedGuest(0xabc,r)==0x44 && current_calls==1 && fex_calls==0);
 assert(current_address==0xabc && current_request.arguments==r.arguments);
 assert(current_request.argument_count==8 && current_request.stack_argument_mode==2);
 assert(!current_request.permit_return_sentinel && current_request.supplied_stack_bytes==0x2000);
 g_effective_guest_cpu_backend=Ps5GuestCpuBackend::FexExperimental;
 g_ps5_fex_bound_depth=2;g_ps5_fex_bound_guest_thread=0xbeef;g_ps5_fex_bound_fs_base=0x123000;
 r.argument_count=6;r.stack_argument_mode=0;r.permit_return_sentinel=true;
 r.supplied_stack_base=0;r.supplied_stack_bytes=0;
 for (auto count:{0u,2u,6u}) {
  r.argument_count=count;
  assert(ExecutePs5NestedGuest(0xdef,r)==0x55);
  assert(fex_entry.address==0xdef && fex_entry.argument_count==count);
  assert(fex_entry.fs_base==0x123000 && fex_entry.stack_base==0 && fex_entry.stack_size==0);
  for(unsigned i=0;i<8;++i)assert(fex_entry.arguments[i]==(i<count?r.arguments[i]:0));
  assert(fex_thread==0xbeef && fex_pthread==0);
  assert(g_ps5_fex_bound_depth==2 && g_ps5_fex_bound_guest_thread==0xbeef);
 }
 auto rejects=[&](const EntryRequest& request) {
  const auto before=fex_calls;
  try { (void)ExecutePs5NestedGuest(0xdef,request);assert(false); }
  catch(const std::runtime_error&){}
  assert(fex_calls==before && current_calls==1);
 };
 r.argument_count=7;rejects(r);r.argument_count=2;
 r.stack_argument_mode=1;rejects(r);r.stack_argument_mode=0;
 r.permit_return_sentinel=false;rejects(r);r.permit_return_sentinel=true;
 r.supplied_stack_base=8;rejects(r);r.supplied_stack_base=0;
 r.supplied_stack_bytes=8;rejects(r);r.supplied_stack_bytes=0;
 r.thread_segment_origin++;rejects(r);r.thread_segment_origin--;
 g_ps5_fex_bound_depth=0;rejects(r);g_ps5_fex_bound_depth=2;
 g_ps5_fex_bound_guest_thread=0;rejects(r);g_ps5_fex_bound_guest_thread=0xbeef;
 fex_success=false;
 try {(void)ExecutePs5NestedGuest(0xdef,r);assert(false);}
 catch(const std::runtime_error& e){assert(std::string(e.what()).find("causal error")!=std::string::npos);}
 assert(current_calls==1 && fex_calls==4); // no silent Current fallback
}
''')

    def test_every_nested_call_site_uses_router(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        for argument in ('handler', 'init_routine', 'initializer'):
            self.assertIn(f'ExecutePs5NestedGuest({argument}, entry)', source)
            self.assertNotIn(f'Lsx4::Translation::ExecuteGuest({argument}, entry)', source)
        self.assertEqual(source.count('Lsx4::Translation::ExecuteGuest('), 2)
        once = execution.block(source, 'if (observed == NeverDone &&')
        self.assertIn('state->store(NeverDone, std::memory_order_release)', once)
        self.assertIn('throw;', once)


if __name__ == '__main__':
    unittest.main()
