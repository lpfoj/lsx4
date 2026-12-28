"""Execute private graphics diagnostics: disabled by default, bounded, no overwrite."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]

class GraphicsProbe(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_optimizer_is_scoped_and_keeps_original_until_validated(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body=execution.block(source,'bool ExecuteVulkanGen5Graphics(')
        self.assertLess(body.index('auto& presenter = g_presenter;'),body.index('presenter.spirv_optimizer_diagnostic'))
        self.assertIn('draw.native_raster_domain &&\n        (presenter.spirv_optimizer_diagnostic||presenter.graphics_spirv_optimizer_live)',body)
        self.assertIn('OptimizeGen5SpirvCandidate(code,storage,error)',body)
        self.assertIn('if(applied)code=storage;',body)
        self.assertIn('graphics_spirv_optimizer_logs<32u',body)
        self.assertIn('if(applied)code=storage;',body)
        adapter=(ROOT/'src/executor/ps5_desktop/gen5_spirv_optimizer.cpp').read_text()
        self.assertLess(adapter.index('validator.Validate(candidate)'),adapter.index('output=std::move(candidate)'))
        for policy in ('SetRunValidator(options,true)','SetPreserveBindings(options,true)','SetPreserveSpecConstants(options,true)'):
            self.assertIn(policy,adapter)
        cmake=(ROOT/'CMakeLists.txt').read_text()
        self.assertIn('target_link_libraries(lsx4_executor_ps5_android PRIVATE SPIRV-Tools-opt)',cmake)
        self.assertNotIn('target_link_libraries(lsx4_executor_android PRIVATE SPIRV-Tools-opt)',cmake)

    def test_marker_ownership_budgets_and_no_overwrite(self):
        header=(ROOT/'src/executor/ps5_desktop/gen5_graphics_probe.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <iterator>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::filesystem::create_directory("probe");
 Gen5GraphicsProbe disabled("probe",123);
 assert(!disabled.Append("disabled"));
 assert(!std::filesystem::exists("probe/ps5-graphics-probes"));
 std::ofstream("probe/diag-ps5-agc-state-trace").put('1');
 Gen5GraphicsProbe zero("probe",0);assert(!zero.Append("zero"));
 Gen5GraphicsProbe active("probe",123);
 assert(!active.Append(std::string(1025,'x')));
 for(unsigned i=0;i<128;++i)assert(active.Append("normal"));
 assert(!active.Append("excess-normal"));
 for(unsigned i=0;i<16;++i)assert(active.Append("fault",true));
 assert(!active.Append("excess-fault",true));
 auto read=[](){std::ifstream in("probe/ps5-graphics-probes/123/events.log");
  return std::string(std::istreambuf_iterator<char>(in),{});};
 const auto saved=read();assert(saved.size()==128*7+16*6);
 Gen5GraphicsProbe collision("probe",123);
 assert(!collision.Append("overwrite"));assert(read()==saved);
}
''')

    def test_optimizer_disabled_build_preserves_fallback(self):
        source=(ROOT/'src/executor/ps5_desktop/gen5_spirv_optimizer.cpp').read_text()
        header=(ROOT/'src/executor/ps5_desktop/gen5_spirv_optimizer.h').as_posix()
        source=source.replace('"executor/ps5_desktop/gen5_spirv_optimizer.h"','"'+header+'"')
        self.execute(source+'\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 const std::vector<uint32_t> original{0x07230203,0x10300,0,3,0};
 const auto saved=original;std::vector<uint32_t> out{123};std::string error="old";
 assert(!OptimizeGen5SpirvCandidate(original,out,error));
 assert(out.empty()&&original==saved&&error=="optimizer-not-built");
}
''')

    def test_resource_metadata_is_bounded_and_never_reads_payload(self):
        header=(ROOT/'src/executor/ps5_desktop/gen5_graphics_probe.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <array>
#include <vector>
#include <iterator>
struct Resource{
 uint64_t guest_address=0x1234,byte_count=256;
 uint32_t width=240,height=135,depth=64,type=10,format=71,tile_mode=0;
 bool read=true,written=false,atomic=false;
 std::array<uint32_t,8> descriptor{1,2,3,4,5,6,7,8};
};
struct Program{std::vector<Resource> buffers,images,samplers;};
int main(){
 std::filesystem::create_directory("resources");
 std::ofstream("resources/diag-ps5-agc-state-trace").put('1');
 Program p;p.buffers.resize(100);p.images.resize(100);p.samplers.resize(100);
 Lsx4::Ps5Desktop::Gen5GraphicsProbe probe("resources",77);
 probe.AppendProgramResources(p,"pixel");
 std::ifstream in("resources/ps5-graphics-probes/77/events.log");
 const std::string text(std::istreambuf_iterator<char>(in),{});
 assert(std::count(text.begin(),text.end(),'\n')==10);
 assert(text.find("extent=240x135x64")!=std::string::npos);
 assert(text.find("descriptor=1,2,3,4,5,6,7,8,")!=std::string::npos);
 assert(text.find("i=4")==std::string::npos);
 assert(p.buffers[0].guest_address==0x1234&&p.images.size()==100);
}
''')

if __name__=='__main__':unittest.main()
