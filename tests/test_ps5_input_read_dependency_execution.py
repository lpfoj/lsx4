"""Execute exact input provenance rule; unknown/GPU owners keep old barriers."""
from pathlib import Path
import unittest
from tests import test_ps5_graphics_pipeline_bundle_cache_execution as compiler

ROOT = Path(__file__).resolve().parents[1]
PREAMBLE = r'''
#include "gen5_input_read_dependency.h"
#include <algorithm>
#include <array>
#include <cassert>
using namespace Lsx4::Ps5Desktop;
'''


class InputReadDependency(unittest.TestCase):
    execute = compiler.GraphicsPipelineBundleCache.execute

    def test_default_off_all_origins_and_invalid_origin_fail_closed(self):
        self.execute(r'''
int main(){
 for(unsigned raw=0;raw<256;++raw)for(bool pinned:{false,true})for(bool selected:{false,true}){
  const auto origin=static_cast<Gen5InputOrigin>(raw);
  const bool expected=pinned&&(!selected||origin!=Gen5InputOrigin::ImmutableHostUpload);
  assert(Gen5InputNeedsDeviceReadBarrier(selected,pinned,origin)==expected);
 }
 assert(Gen5InputNeedsDeviceReadBarrier(false,true,Gen5InputOrigin::ImmutableHostUpload));
 assert(!Gen5InputNeedsDeviceReadBarrier(true,true,Gen5InputOrigin::ImmutableHostUpload));
 assert(Gen5InputNeedsDeviceReadBarrier(true,true,Gen5InputOrigin::QueuedGpuOutput));
 assert(Gen5InputNeedsDeviceReadBarrier(true,true,Gen5InputOrigin::Unknown));
}
''', preamble=PREAMBLE)

    def test_mixed_inputs_preserve_device_barrier(self):
        self.execute(r'''
struct Input{bool pinned{};Gen5InputOrigin origin{};};
int main(){
 const Input host{true,Gen5InputOrigin::ImmutableHostUpload};
 std::array<Input,4> inputs{host,host,host,{false,Gen5InputOrigin::Unknown}};
 const auto needs=[](const auto& b){return Gen5InputNeedsDeviceReadBarrier(true,b.pinned,b.origin);};
 assert(!std::ranges::any_of(inputs,needs));
 inputs[3]={true,Gen5InputOrigin::QueuedGpuOutput};
 assert(std::ranges::any_of(inputs,needs));
 inputs[3]={true,Gen5InputOrigin::Unknown};
 assert(std::ranges::any_of(inputs,needs));
}
''', preamble=PREAMBLE)

    def test_actual_adapter_has_distinct_owner_provenance_and_strict_gate(self):
        source = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        self.assertIn('Gen5InputOrigin input_origin{};', source)
        self.assertEqual(source.count('buffer.input_origin = Gen5InputOrigin::ImmutableHostUpload;'), 2)
        for name in ('BorrowGen5ReadonlyBuffer', 'SealGen5ReadonlyBuffer'):
            function = source.split('bool '+name if name.startswith('Borrow') else 'void '+name,1)[1].split('\n}\n',1)[0]
            self.assertIn('Gen5InputOrigin::ImmutableHostUpload', function)
            self.assertIn('std::move(pin)', function)
        for name in ('BorrowGen5ResidentBuffer', 'BorrowGen5ResidentVertexBuffer'):
            function = source.split('bool '+name,1)[1].split('\n}\n',1)[0]
            self.assertIn('Gen5InputOrigin::QueuedGpuOutput', function)
            self.assertNotIn('Gen5InputOrigin::ImmutableHostUpload', function)
        self.assertIn('presenter.host_input_read_dependencies = presenter.reference_combat_flow &&\n'
                      '            Ps5TitleScopedDiagnosticEnabled("diag-ps5-host-input-read-dependencies-scoped");',source)
        for group in ('vertex_buffers','pixel_buffers','fetch_buffers'):
            self.assertIn('std::ranges::any_of('+group+',needs_device_input)',source)
        self.assertIn('if(presenter.resident_buffer_flow && shader_device_input)',source)
        self.assertIn('if (presenter.resident_buffer_flow && vertex_device_input)',source)

        self.assertIn('RecordGen5PendingShaderOrder(presenter, command_buffer)',source)
        self.assertIn('VK_ACCESS_TRANSFER_WRITE_BIT,VK_ACCESS_TRANSFER_READ_BIT',source)


if __name__=='__main__':unittest.main()
