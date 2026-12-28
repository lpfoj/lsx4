"""Execute production generation ownership and deferred pin-handoff predicates."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from tests.test_pthread_cond_deadline_execution import compiler_command
from tests.test_pthread_lifetime_execution import function

ROOT = Path(os.environ.get('LSX4_TEST_ROOT', Path(__file__).resolve().parents[1]))
ADAPTER = ROOT / 'build/l65/adapter-source'
CORE = ROOT / 'build/l65/fex-source/FEXCore/Source/Interface/Core'
CANDIDATE = os.environ.get('LSX4_HOST_MMAP_CANDIDATE')

PREAMBLE = r'''
#include <algorithm>
#include <array>
#include <atomic>
#include <cstdint>
#include <iostream>
#include <memory>
#include <ranges>
#include <stdexcept>
#include <thread>
#include <vector>
#include "deferred_signal_protocol.h"
static void require(bool b,const char* reason){if(!b)throw std::runtime_error(reason);}
constexpr uint32_t LSX4_FEX_GUEST_MEMORY_ACCESS_READ=1,LSX4_FEX_GUEST_MEMORY_ACCESS_WRITE=2;
constexpr uint32_t LSX4_FEX_GUEST_MEMORY_ACCESS_NO_HOST_REENTRY=4,LSX4_FEX_GUEST_MEMORY_ACCESS_NO_EXECUTABLE_REGISTRY_PIN=8;
__FLAGS__
namespace FEXCore::CPU{
__RANGES__;
static std::atomic<int> deleted{};
struct CodeBuffer{
 std::shared_ptr<CodeBufferGenerationRanges> GenerationRanges;
 std::array<unsigned char,256> bytes{};
 explicit CodeBuffer(std::shared_ptr<CodeBufferGenerationRanges> ranges):GenerationRanges(std::move(ranges)){
  require(GenerationRanges->Publish(bytes.data(),bytes.size()),"publish generation range");bytes[32]=0x71;
 }
 ~CodeBuffer(){deleted.fetch_add(1);}
};
struct CPUBackend{
 std::shared_ptr<CodeBuffer> CurrentCodeBuffer;
 std::vector<std::shared_ptr<CodeBuffer>> SignalHandlerCodeBuffers;
 bool IsAddressInCodeBuffer(uintptr_t Address)const;
};
struct SharedCodeBufferManager{
 std::vector<std::vector<std::shared_ptr<CodeBuffer>>> RetiredGenerations;
 std::atomic<uint64_t> TelemetryRetiredGenerations{},TelemetryRetiredSegments{};
 void PruneRetiredGenerations();
};
__OWNERSHIP__
__PRUNE__
}
'''

HARNESS = r'''
int main(){try{
 using namespace FEXCore::CPU;
 using lsx4::fex2608::CanReleaseSharedJitPinBeforeLease;
 for(bool through_signal:{false,true}){
  deleted=0;auto ranges=std::make_shared<CodeBufferGenerationRanges>();
  auto first=std::make_shared<CodeBuffer>(ranges),last=std::make_shared<CodeBuffer>(ranges);
  auto* exact_inline_tail=first->bytes.data()+32;const auto pc=reinterpret_cast<uintptr_t>(first->bytes.data()+16);
  CPUBackend backend;SharedCodeBufferManager manager;
  manager.RetiredGenerations.push_back({first,last});
  if(through_signal)backend.SignalHandlerCodeBuffers.push_back(last);else backend.CurrentCodeBuffer=last;
  first.reset();last.reset();
  require(backend.IsAddressInCodeBuffer(pc),"earlier segment not owned through later generation segment");
  bool registry_pin=true;
  if(CanReleaseSharedJitPinBeforeLease(true,backend.IsAddressInCodeBuffer(pc),true,17,17))registry_pin=false;
  require(!registry_pin,"strong owner did not accept handoff");
  // Execute the actual production pruning algorithm concurrently with the
  // landing's code/inline-tail access, after the registry pin is released.
  auto pruning=std::thread([&]{for(int i=0;i<10000;++i)manager.PruneRetiredGenerations();});
  for(int i=0;i<10000;++i)require(*exact_inline_tail==0x71,"JIT inline metadata disappeared after handoff");
  pruning.join();require(deleted==0&&manager.RetiredGenerations.size()==1,"partial generation pruned despite external owner");
  backend.CurrentCodeBuffer.reset();backend.SignalHandlerCodeBuffers.clear();manager.PruneRetiredGenerations();
  require(deleted==2&&manager.RetiredGenerations.empty(),"generation not retired after final strong owner release");
 }
 require(!CanReleaseSharedJitPinBeforeLease(false,true,true,17,17),"persistent cache released registry pin");
 require(!CanReleaseSharedJitPinBeforeLease(true,false,true,17,17),"unproven PC released pin");
 require(!CanReleaseSharedJitPinBeforeLease(true,true,false,17,17),"inactive thread released pin");
 require(!CanReleaseSharedJitPinBeforeLease(true,true,true,0,0),"unbound thread released pin");
 require(!CanReleaseSharedJitPinBeforeLease(true,true,true,17,18),"foreign thread released pin");
 require(DeferredAtomicLeaseAccessFlags(true,true)==15,"pinless write request contract");
 require(DeferredAtomicLeaseAccessFlags(false,true)==13,"pinless read request contract");
 require(DeferredAtomicLeaseAccessFlags(true,false)==7,"pinned write contract changed");
 require((DeferredAtomicLeaseAccessFlags(true,true)&~LSX4_FEX_GUEST_MEMORY_ACCESS_NO_EXECUTABLE_REGISTRY_PIN)==7,"compatibility retry lost NO_HOST_REENTRY");
 std::cout<<"PASS production generation prune/ownership, earlier segments, persistent/unproven gates, pinless flags\n";
 return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
'''


class DeferredOwnerHandoffExecution(unittest.TestCase):
    def test_production_generation_owner_and_protocol(self):
        bridge_path = ADAPTER / 'src/fex_context_bridge.cpp'
        protocol_path = ADAPTER / 'src/deferred_signal_protocol.h'
        if CANDIDATE:
            bridge_path = Path(CANDIDATE) / 'fex_context_bridge.cpp.pinless.candidate'
            protocol_path = Path(CANDIDATE) / 'deferred_signal_protocol.h.pinless.candidate'
        bridge = bridge_path.read_text()
        source = PREAMBLE.replace('__FLAGS__', function(bridge, 'constexpr uint32_t DeferredAtomicLeaseAccessFlags('))
        source = source.replace('__RANGES__', function((CORE / 'SharedCodeBufferManager.h').read_text(), 'struct CodeBufferGenerationRanges'))
        source = source.replace('__OWNERSHIP__', function((CORE / 'CPUBackend.cpp').read_text(), 'bool CPUBackend::IsAddressInCodeBuffer('))
        source = source.replace('__PRUNE__', function((CORE / 'SharedCodeBufferManager.cpp').read_text(), 'void SharedCodeBufferManager::PruneRetiredGenerations('))
        command, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-code-owner-') as directory:
            directory = Path(directory)
            (directory / 'deferred_signal_protocol.h').write_bytes(protocol_path.read_bytes())
            cpp = directory / 'test.cpp'; cpp.write_text(source + HARNESS)
            binary = directory / ('test.exe' if os.name == 'nt' else 'test')
            args = command + ([str(cpp), '/Fe:' + str(binary)] if msvc else [str(cpp), '-pthread', '-o', str(binary)])
            result = subprocess.run(args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())

    def test_landing_retains_no_reentry_on_compatibility_retry(self):
        path = (Path(CANDIDATE) / 'fex_context_bridge.cpp.pinless.candidate') if CANDIDATE else ADAPTER / 'src/fex_context_bridge.cpp'
        body = function(path.read_text(), 'lsx4_fex2608_process_deferred_signal(ThreadRecord *record) noexcept')
        self.assertLess(body.index('const auto pinned_kind'), body.index('ReleaseDeferredPin(record)'))
        self.assertLess(body.index('ReleaseDeferredPin(record)'), body.index('record->host_callbacks->acquire_guest_memory_lease('))
        self.assertIn('access_flags & ~LSX4_FEX_GUEST_MEMORY_ACCESS_NO_EXECUTABLE_REGISTRY_PIN', body)
        self.assertNotIn('permission_flags', body)


if __name__ == '__main__':
    unittest.main()
