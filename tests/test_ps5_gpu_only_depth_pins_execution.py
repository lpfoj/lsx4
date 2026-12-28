"""GPU-only physical pins, actual runtime/mutation adapters, pending retirement."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_protected_output_integration_execution as protected
from tests import test_ps5_pending_depth_carry_execution as depth
from tests import test_ps5_amm_compact_execution as amm

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'src/executor/ps5_desktop'
HEADER = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+(BASE/'gen5_gpu_only_amm_pins.h').as_posix()+'"\n'

class GpuOnlyDepthPins(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_complete_nonaliased_physical_owner_bounds_capacity_and_disable(self):
        self.execute(HEADER+r'''
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
struct Mapping{uint64_t address,byte_count,direct_offset;unsigned guest_protection,gpu_protection;};
int main(){
 using Pins=Gen5GpuOnlyAmmPins;Pins pins;
 std::vector<Mapping>m{{0x200000,0x10000,0x10000,0,0x30}};
 const auto get=[&](uint64_t a=0x204000,uint64_t n=0x4000,uint64_t owner=7){
  return pins.Acquire(std::span<const Mapping>{m},a,n,owner,0x100000);};
 auto pin=get();assert(pin&&pin->physical==0x14000&&get()==pin);
 assert(pins.ConflictsVirtual(0x204001,1)&&!pins.ConflictsVirtual(0x208000,1));
 assert(pins.ConflictsPhysical(0x14001,1)&&!pins.ConflictsPhysical(0x18000,1));
 assert(!get(0,1)&&!get(0x204000,0)&&!get(0x204000,1,0)&&!get(UINT64_MAX-1,4));
 assert(!get(0x1fffff,2)&&!get(0x208000,0x8001));
 for(unsigned cpu:{1,2,3,4,7}){m[0].guest_protection=cpu;assert(!get());}m[0].guest_protection=0;
 for(unsigned gpu:{0,0x10,0x20}){m[0].gpu_protection=gpu;assert(!get());}m[0].gpu_protection=0x30;
 for(unsigned cpu:{0,1,3}){m.push_back({0x300000,0x4000,0x16000,cpu,0x30});assert(!get());m.pop_back();}
 m.push_back(m[0]);assert(!get());m.pop_back();
 m.push_back({0x300000,0x4000,0x18000,3,0x30});assert(get()==pin);m.pop_back();
 m[0].direct_offset=UINT64_MAX;assert(!get());m[0].direct_offset=0x10000;
 auto changed=get(0x204000,0x4000,8);assert(changed&&changed!=pin);changed.reset();
 std::vector<Pins::Pin>held{pin};for(unsigned i=0;i<63;++i){auto p=get(0x204000+i,1,9);assert(p);held.push_back(p);}
 assert(!get(0x204080,1,9));held.pop_back();assert(get(0x204080,1,9));
 pins.DisableAdmission();assert(!get()&&pins.ConflictsVirtual(0x204000,1));
 held.clear();pin.reset();assert(!pins.ConflictsVirtual(0x204000,1)&&!get());
}
''')

    def runtime_fixture(self):
        src=(BASE/'runtime_api.cpp').read_text()
        code=protected.ProtectedOutputIntegration().runtime_fixture()
        code=HEADER+code
        code=code.replace('struct Runtime{',r'''
struct AmmGuestMapping{uint64_t address,byte_count,direct_offset;unsigned guest_protection;bool automatic;unsigned gpu_protection;};
Gen5GpuOnlyAmmPins g_ps5_gpu_only_amm_pins;
constexpr uint64_t Ps5DirectMemorySize=0x100000;
struct Runtime{int amm_physical_fd=7;std::vector<AmmGuestMapping>amm_guest_mappings;''')
        code=code.replace(' static inline std::mutex copy_mutex_;',
            support.block(src,'    static std::shared_ptr<const void> AcquireGpuOnlyRange(')+'\n static inline std::mutex copy_mutex_;')
        code+='\n'+support.block(src,'bool Ps5OutputBeforeMutationLocked(')
        return code

    def test_actual_admission_and_vm_gap_disable_with_no_permission_changes(self):
        self.execute(self.runtime_fixture()+r'''
int main(){GpuGuestMemoryContext c;auto&v=g_runtime.mappings.value;v.protection=0;
 g_runtime.amm_guest_mappings={{A,16384,0,0,false,0x30}};
 const auto get=[&]{return c.AcquireGpuOnlyRange(&c,A,8192);};
 auto pin=get();assert(pin&&get()==pin);
 assert(!Ps5OutputBeforeMutationLocked(A+1,1));
 assert(Ps5OutputBeforeMutationLocked(A+16384,1));assert(get()==pin);
 g_ps5_outputs_admit=false;assert(!get());g_ps5_outputs_admit=true;
 g_ps5_outputs_started=false;assert(!get());g_ps5_outputs_started=true;
 g_runtime.amm_physical_fd=-1;assert(!get());g_runtime.amm_physical_fd=7;
 g_runtime.shutdown_requested=true;assert(!get());g_runtime.shutdown_requested=false;
 c.admitted_generation_=6;assert(!get());c.admitted_generation_=7;
 v.protection=3;assert(!get());v.protection=0;
 Snapshot snapshot;snapshot.ranges.push_back({A+4,std::vector<uint8_t>(1)});
 g_active_submit_resource_snapshot=&snapshot;assert(!get());g_active_submit_resource_snapshot=nullptr;
 assert(!c.AcquireGpuOnlyRange(nullptr,A,8192));
 assert(!c.AcquireGpuOnlyRange(&c,UINT64_MAX-4,8192));
 assert(!c.AcquireGpuOnlyRange(&c,A,32768));
 assert(get()==pin&&g_ps5_immutable_pages.calls==0);
 pin.reset();assert(Ps5OutputBeforeMutationLocked(A+1,1));
 // Pin admission is now permanently off BEFORE a caller can drop runtime.mutex
 // to mprotect; stale AMM metadata cannot allow a new pin in the syscall gap.
 assert(!get());assert(Ps5OutputBeforeMutationLocked(A,8192));
}
''')

    def test_actual_amm_unmap_and_new_alias_block_until_last_pin_release(self):


        captured=[];fixture=amm.Ps5AmmCompact()
        fixture.execute=captured.append
        fixture.test_partial_unmap_preserves_owned_survivors_aliases_and_failure_state()
        code=captured[0].split('int main(){',1)[0]
        code=code.replace('void* mmap(void*,size_t,int,int,int,int64_t){assert(false);return MAP_FAILED;}',
            'unsigned map_calls{};void* mmap(void*a,size_t,int,int,int,int64_t){++map_calls;return a;}')
        start=code.index('bool RegisterAmmGuestMappingLocked(')
        code=HEADER+code[:start]+r'''
using namespace Lsx4::Ps5Desktop;
Gen5GpuOnlyAmmPins g_ps5_gpu_only_amm_pins;
struct Watch{bool ExposeVirtual(uint64_t,uint64_t){return true;}
 bool Disable(){return true;}bool BeforeNewAlias(uint64_t,uint64_t){return true;}}g_ps5_immutable_pages;
bool Ps5PublishWatchViewsLocked(std::span<const AmmGuestMapping>){return true;}
#define __ANDROID__ 1
'''+code[start:]
        self.execute(code+r'''
int main(){constexpr uint64_t a=0x50000000,b=0x60000000;
 g_runtime.amm_physical_fd=7;g_runtime.direct_allocations={{0,0x10000,0x4000,0,false}};
 assert(ExecuteAmmCurrent(9,a,0x4000,0,0x30,0)==0);
 const auto owner=g_runtime.mappings.Find(a,0x4000,0)->owner_token;
 auto pin=g_ps5_gpu_only_amm_pins.Acquire(std::span<const AmmGuestMapping>{g_runtime.amm_guest_mappings},a,0x4000,owner,Ps5DirectMemorySize);
 assert(pin);auto second=pin;const auto maps=map_calls,unmaps=unmap_calls;
 assert(ExecuteAmmCurrent(10,a,0x4000,0,0,0)==0x80020010&&unmap_calls==unmaps);
 for(unsigned rights:{1,3,0x30})assert(ExecuteAmmCurrent(9,b,0x4000,0,rights,0)==0x80020010);
 assert(map_calls==maps&&g_runtime.amm_guest_mappings.size()==1);
 // Unrelated physical range is still admitted normally.
 assert(ExecuteAmmCurrent(9,b,0x4000,0x4000,3,0)==0);
 pin.reset();assert(ExecuteAmmCurrent(10,a,0x4000,0,0,0)==0x80020010);
 second.reset();assert(ExecuteAmmCurrent(10,a,0x4000,0,0,0)==0);
 assert(!g_ps5_gpu_only_amm_pins.ConflictsPhysical(0,0x4000));
 assert(ExecuteAmmCurrent(9,a,0x4000,0,3,0)==0);
 assert(g_runtime.mappings.Find(a,0x4000,3)->owner_token!=owner);
}
''')

    def test_actual_pending_split_keeps_pins_until_retirement_even_on_error(self):
        cpp=depth.PendingDepthCarry().fixture()
        depth.PendingDepthCarry().execute(cpp+r'''
int main(){for(unsigned scenario=0;scenario<4;++scenario){
 Presenter p;reset_carry(p);unsigned destroyed{};
 g_pending_depth_mapping_pins[0]=std::shared_ptr<const void>(new int(1),[&](const void*v){
  assert(!inflight&&busy_ids.empty());++destroyed;delete static_cast<const int*>(v);});
 enqueue(p,200);kick(p);expected_live_owners=1;
 if(scenario==1)fail_write_at=1;
 if(scenario==2){injected_wait_result=VK_ERROR_OUT_OF_HOST_MEMORY;drain_results={VK_SUCCESS};}
 if(scenario==3)injected_wait_result=VK_ERROR_DEVICE_LOST;
 bool carried{};ReleaseGen5PendingColorsLocked(p,read,write,nullptr,true,&carried);
 if(scenario==0){assert(carried&&!destroyed&&g_pending_depth_mapping_pins[0]);
  ReleaseGen5PendingColorsLocked(p,read,write,nullptr);}
 else assert(!carried);
 assert(destroyed==1&&!g_pending_depth_mapping_pins[0]&&!inflight);
}}
''',preamble='')

    def test_actual_initial_pin_and_carry_predicate_no_retroactive_or_partial_admission(self):
        source=(BASE/'vulkan_presenter.cpp').read_text()
        predicate=support.block(source,'    const auto can_carry_depth = [&] {')+';'
        begin=source.index('    std::array<std::shared_ptr<const void>, 3> new_depth_mapping_pins;')
        end=source.index('\n#endif',begin)
        initial=source[begin:end]
        cpp=HEADER+'#include "'+(BASE/'agc_htile_uniform.h').as_posix()+'"\n'+depth.PendingDepthCarry().fixture()+r'''
struct Mapping{uint64_t address,byte_count,direct_offset;unsigned guest_protection,gpu_protection;};
Gen5GpuOnlyAmmPins pins;std::vector<Mapping>mappings;unsigned denied{};
using VulkanGen5CheckPrivateRange=bool(*)(void*,uint64_t,size_t);
using VulkanGen5AcquireGpuOnlyRange=std::shared_ptr<const void>(*)(void*,uint64_t,size_t);
bool private_range(void*,uint64_t,size_t){return false;}
std::shared_ptr<const void> acquire_range(void*,uint64_t a,size_t n){
 if(a==denied)return {};return pins.Acquire(std::span<const Mapping>{mappings},a,n,7,0x10000000);}
VulkanGen5CheckPrivateRange ResolveVulkanGen5CheckPrivateRange(VulkanGen5ReadBytes,VulkanGen5WriteBytes){return private_range;}
VulkanGen5AcquireGpuOnlyRange ResolveVulkanGen5AcquireGpuOnlyRange(VulkanGen5ReadBytes,VulkanGen5WriteBytes){return acquire_range;}
auto prepare(Presenter&presenter,const AgcDepthAttachment&depth_attachment,bool adopt_depth=false){
 const bool defer_depth=true;auto submitted_read_bytes=read;auto submitted_write_bytes=write;void*submitted_memory_context=nullptr;
 const unsigned render_width=640,render_height=360;
 const auto depth_addresses=g_pending_colors.depth_addresses;const auto depth_bytes=g_pending_colors.depth_bytes;
 const auto depth_tiles=g_pending_colors.depth_tiles;
'''+initial+r'''
 return new_depth_mapping_pins;
}
bool carry(Presenter&presenter,const AgcDepthAttachment&depth_attachment){
 const bool defer_depth=true;auto submitted_read_bytes=read;auto submitted_write_bytes=write;void*submitted_memory_context=nullptr;
 const unsigned render_width=640,render_height=360;auto&pending_colors=g_pending_colors;
'''+predicate+r'''
 return can_carry_depth();
}
int main(){Presenter p;reset_carry(p);p.protected_output=true;auto d=attachment();auto&g=g_pending_colors;
 g.depth_addresses={0x10000000,0x20000000};g.htile_address=0x30000000;
 d.depth_address=g.depth_addresses[0];d.stencil_address=g.depth_addresses[1];d.htile_address=g.htile_address;
 g.htile_bytes=AgcHtileStorageBytes(640,360);
 mappings={{g.depth_addresses[0],g.depth_guest_sizes[0],0,0,0x30},
  {g.depth_addresses[1],g.depth_guest_sizes[1],0x400000,0,0x30},
  {g.htile_address,g.htile_bytes,0x800000,0,0x30}};
 assert(!carry(p,d)); // Current GPU-only mapping alone is insufficient.
 auto initial=prepare(p,d);for(auto&pin:initial)assert(pin);
 g_pending_depth_mapping_pins=std::move(initial);assert(carry(p,d));
 g.stale=true;assert(!carry(p,d));g.stale=false;
 p.protected_output=false;assert(!carry(p,d));p.protected_output=true;
 g_pending_depth_mapping_pins={};assert(!carry(p,d));
 denied=d.stencil_address;auto partial=prepare(p,d);for(auto&pin:partial)assert(!pin);
 assert(!pins.ConflictsPhysical(0,0x10000000));denied=0;
 auto adopted=prepare(p,d,true);for(auto&pin:adopted)assert(!pin);
 auto fresh=prepare(p,d);g_pending_depth_mapping_pins=std::move(fresh);assert(carry(p,d));
 // An acquired pin is revalidated; permanent admission withdrawal forces
 // ordinary publication rather than turning a retained pointer into freshness.
 pins.DisableAdmission();assert(!carry(p,d));g_pending_depth_mapping_pins={};
}
'''
        depth.PendingDepthCarry().execute(cpp,preamble='')

    def test_ps4_all_changed_translation_units_identical_and_pin_before_snapshot(self):
        archive=Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-codex-aaa-builds-20261014/sons-private-pending-depth-20261018/source-frozen')
        compiler,env,msvc=support.compiler_command()
        for name in ('runtime_api.cpp','vulkan_presenter.cpp','vulkan_presenter.h'):
            baseline=archive/name
            self.assertTrue(baseline.is_file(),str(baseline))
            tokens=[]
            with tempfile.TemporaryDirectory(prefix='lsx4-amm-pins-ps4-') as folder:
                cpp=Path(folder)/'compare.cpp'
                for path in (baseline,BASE/name):
                    source=re.sub(r'^\s*#include[^\n]*','',path.read_text(),flags=re.M)
                    cpp.write_text('#define __ANDROID__ 1\n'+source.replace('__LINE__','TEST_LINE'))
                    result=subprocess.run(compiler+(['/EP',str(cpp)] if msvc else ['-E','-P',str(cpp)]),cwd=folder,env=env,capture_output=True,text=True)
                    self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                    tokens.append(re.findall(r'\w+|[^\s]',result.stdout))
            self.assertEqual(tokens[0],tokens[1],name)
        source=(BASE/'vulkan_presenter.cpp').read_text()
        acquire=source.index('new_depth_mapping_pins[plane] = acquire')
        snapshot=source.index('auto& snapshot=depth_guest_snapshots[plane];',acquire)
        commit=source.index('g_pending_depth_mapping_pins = std::move(new_depth_mapping_pins)',snapshot)
        self.assertLess(acquire,snapshot);self.assertLess(snapshot,commit)
        self.assertIn('pin && gpu_range && gpu_range(submitted_memory_context, address, bytes) == pin',source)
        runtime=(BASE/'runtime_api.cpp').read_text()
        resolver=support.block(runtime,'VulkanGen5AcquireGpuOnlyRange ResolveVulkanGen5AcquireGpuOnlyRange(')
        self.assertIn('read == &GpuGuestMemoryContext::Read && write == &GpuGuestMemoryContext::Write',resolver)

if __name__=='__main__':unittest.main()
