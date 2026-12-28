"""Execute real PS5 buffer admission/borrowing and draw ownership on the host."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_graphics_pipeline_bundle_cache_execution as vulkan

ROOT = Path(__file__).resolve().parents[1]


class ImmutableGeometry(unittest.TestCase):
    execute = vulkan.GraphicsPipelineBundleCache.execute

    def fixture(self):
        text = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        binding = (ROOT/'src/executor/ps5_desktop/gen5_compute_recompiler.h').read_text()
        types = '\n'.join(support.block(text, name) + ';' for name in (
            'struct Gen5ReusableHostBuffer {', 'struct Gen5CpuLinearUploadDeleter {',
            'struct Gen5PendingAwareMemory {'))
        return r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
#include <vulkan/vulkan.h>
#include "gen5_immutable_buffer_cache.h"
#include "gen5_final_owner_allocation_pool.h"
#include "gen5_upload_initialization.h"
#include "gen5_input_read_dependency.h"
#include <algorithm>
#include <cassert>
#include <cstring>
#include <cstdlib>
#include <limits>
#include <set>
#include <vector>
using namespace Lsx4::Ps5Desktop;
template<class T>T H(uintptr_t n){return (T)n;}
unsigned frees{},unmaps{},destroys{},creates{},reads{},compares{},publishes{},breaks{};
unsigned next=10;bool accessible=true,compare_supported=true,publish_ok=true,device_alive=true;
bool fail_allocation{};
void* operator new(size_t n){if(fail_allocation){fail_allocation=false;throw std::bad_alloc();}
 if(auto*p=std::malloc(n?n:1))return p;throw std::bad_alloc();}
void operator delete(void*p)noexcept{std::free(p);}
void operator delete(void*p,size_t)noexcept{std::free(p);}
std::set<uintptr_t> busy;
VKAPI_ATTR void VKAPI_CALL vkUnmapMemory(VkDevice,VkDeviceMemory){assert(device_alive);++unmaps;}
VKAPI_ATTR void VKAPI_CALL vkDestroyBuffer(VkDevice,VkBuffer b,const VkAllocationCallbacks*){
 assert(device_alive&&!busy.contains((uintptr_t)b));++destroys;}
VKAPI_ATTR void VKAPI_CALL vkFreeMemory(VkDevice,VkDeviceMemory m,const VkAllocationCallbacks*){++frees;delete[] (uint8_t*)m;}
using VulkanGen5ReadBytes=bool(*)(void*,uint64_t,void*,size_t);
using VulkanGen5WriteBytes=bool(*)(void*,uint64_t,const void*,size_t);
using VulkanGen5FillBytes=bool(*)(void*,uint64_t,const void*,size_t,size_t);
using VulkanGen5CompareBytes=bool(*)(void*,uint64_t,std::span<const uint8_t>);
''' + types + r'''
using Gen5HostBufferKey=std::array<uint64_t,3>;
using Gen5ReadonlyAllocationPool=Gen5FinalOwnerAllocationPool<Gen5HostBufferKey,
 Gen5ReusableHostBuffer,Gen5CpuLinearUploadDeleter,64u,64u*1024u*1024u>;
using Gen5GraphicsReadonlyBuffers=Gen5ImmutableBufferCache<Gen5ReusableHostBuffer,Gen5ReadonlyAllocationPool::CacheDeleter>;
struct Presenter{bool graphics_readonly_buffers_diagnostic=true,permanently_failed=false,render_capture=false;
 bool reference_combat_flow=false;
 bool readonly_buffer_allocation_recycling=false;Gen5ReadonlyAllocationPool readonly_buffer_allocations;
 struct Scope{bool selected=false;bool Selects(uint64_t,uint64_t)const{return selected;}}gpu_validation_scope;
 uint64_t graphics_pipeline_device_generation=1;VkDevice device=H<VkDevice>(1);
 Gen5GraphicsReadonlyBuffers graphics_readonly_buffers;};
std::array<uint8_t,4096> guest_bytes{};
bool Read(void*,uint64_t,void*out,size_t n){++reads;if(!accessible||n>guest_bytes.size())return false;
 memcpy(out,guest_bytes.data(),n);return true;}
bool Compare(void*,uint64_t,std::span<const uint8_t> e){++compares;
 return accessible&&e.size()<=guest_bytes.size()&&!memcmp(e.data(),guest_bytes.data(),e.size());}
VulkanGen5CompareBytes ResolveVulkanGen5CompareBytes(VulkanGen5ReadBytes r){return r==Read&&compare_supported?Compare:nullptr;}
using VulkanGen5CompareRetainedBytes=bool(*)(void*,uint64_t,std::span<const uint8_t>,Gen5MemoryContentProof&);
VulkanGen5CompareRetainedBytes ResolveVulkanGen5CompareRetainedBytes(VulkanGen5ReadBytes){return nullptr;}
struct{bool dirty{};}g_pending_colors;
bool Gen5PendingColorsOverlap(uint64_t,size_t){return g_pending_colors.dirty;}
void BreakVulkanGen5DrawRun(unsigned){++breaks;}
bool PublishGen5PendingColorsLocked(Presenter&,VulkanGen5ReadBytes,VulkanGen5WriteBytes,void*){
 ++publishes;if(!publish_ok)return false;guest_bytes.fill(91);g_pending_colors.dirty=false;return true;}
''' + support.block(binding, 'struct Gen5BufferBinding {') + ';\n' + '\n'.join(
            support.block(text, name) for name in ('bool Gen5ReadonlyBufferCandidate(',
                'bool BorrowGen5ReadonlyBuffer(', 'void SealGen5ReadonlyBuffer(')) + r'''
using NativeBuffer=Gen5ReusableHostBuffer;
void private_destroy(NativeBuffer&b){if(b.readonly_pin){b={};return;}
 Gen5CpuLinearUploadDeleter{H<VkDevice>(1),vkUnmapMemory,vkDestroyBuffer,vkFreeMemory}(b);}
NativeBuffer fresh(size_t n){++creates;NativeBuffer b;b.buffer=H<VkBuffer>(next++);
 b.map=new uint8_t[n];b.memory=(VkDeviceMemory)b.map;b.size=b.capacity=b.allocation_bytes=n;
 b.usage=VK_BUFFER_USAGE_STORAGE_BUFFER_BIT;b.cached_readback=true;assert(Read(nullptr,100,b.map,n));return b;}
Gen5BufferBinding binding(){Gen5BufferBinding b;b.guest_address=100;b.byte_count=4096;b.read=true;return b;}
Gen5PendingAwareMemory memory{Read,nullptr,nullptr,nullptr};
'''

    def test_actual_seal_recycles_only_after_last_real_draw_pin_and_checks_creation_domain(self):
        self.execute(self.fixture()+r'''
int main(){Presenter p;p.reference_combat_flow=true;p.readonly_buffer_allocation_recycling=true;
 using Pool=Gen5ReadonlyAllocationPool;Pool::Domain domain{1,1};
 assert(p.readonly_buffer_allocations.Open(domain));auto g=binding();guest_bytes.fill(17);
 NativeBuffer b=fresh(4096);b.prefer_cached=true;auto handle=b.buffer;
 SealGen5ReadonlyBuffer(p,g,b);assert(b.readonly_pin);busy.insert((uintptr_t)handle);
 NativeBuffer draw=b; b={};p.graphics_readonly_buffers.ClearLookup();
 NativeBuffer out;Gen5HostBufferKey key{4096,VK_BUFFER_USAGE_STORAGE_BUFFER_BIT,true};
 assert(!p.readonly_buffer_allocations.Take(domain,key,SIZE_MAX,out));assert(!destroys);
 // Real native retirement releases the final draw pin, not cache eviction.
 busy.clear();draw={};assert(!destroys&&p.readonly_buffer_allocations.Snapshot().entries==1);
 assert(!p.readonly_buffer_allocations.Take({1,2},key,SIZE_MAX,out));
 auto mismatch=key;mismatch[1]=VK_BUFFER_USAGE_VERTEX_BUFFER_BIT;
 assert(!p.readonly_buffer_allocations.Take(domain,mismatch,SIZE_MAX,out));
 mismatch=key;mismatch[2]=false;assert(!p.readonly_buffer_allocations.Take(domain,mismatch,SIZE_MAX,out));
 mismatch=key;mismatch[0]=8192;assert(!p.readonly_buffer_allocations.Take(domain,mismatch,SIZE_MAX,out));
 assert(!p.readonly_buffer_allocations.Take(domain,key,4095,out));
 assert(p.readonly_buffer_allocations.Take(domain,key,4096,out)&&out.buffer==handle&&!out.readonly_pin);
 // The original entire checked reader is still mandatory for the new producer.
 guest_bytes.fill(93);assert(Read(nullptr,g.guest_address,out.map,g.byte_count));
 SealGen5ReadonlyBuffer(p,g,out);assert(out.readonly_pin);
 NativeBuffer hit;assert(BorrowGen5ReadonlyBuffer(p,g,memory,hit));
 assert(((uint8_t*)hit.map)[4095]==93);guest_bytes[4095]=94;
 NativeBuffer miss;assert(!BorrowGen5ReadonlyBuffer(p,g,memory,miss));
 p.graphics_readonly_buffers.ClearLookup();out={};
 p.readonly_buffer_allocations.Close();assert(!destroys);assert(p.readonly_buffer_allocations.Open({1,2}));
 // Late owners cannot refill the reopened device generation.
 hit={};assert(destroys==1&&!p.readonly_buffer_allocations.Snapshot().entries);
 p.readonly_buffer_allocations.Close();assert(frees==1&&unmaps==1);
}
''', preamble='')

    def test_pool_wiring_is_default_off_qualified_and_reuses_only_exact_ci_before_fresh_upload(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        self.assertIn('readonly_buffer_allocation_recycling = presenter.frame_buffer_recycler &&',text)
        self.assertIn('Ps5TitleScopedDiagnosticEnabled("diag-ps5-readonly-allocation-recycler-scoped")',text)
        graphics=support.block(text,'bool ExecuteVulkanGen5Graphics(')


        create=graphics[graphics.index('    const auto create_buffer ='):graphics.index('    const auto create_guest_buffers =')]
        at=create.index('presenter.readonly_buffer_allocations.Take(')
        self.assertIn('Gen5HostBufferKey{requested_size, usage, prefer_cached}, maximum_allocation, buffer)',create[at:])
        self.assertIn('return initialize();',create[at:at+500])
        self.assertLess(at,create.index('presenter.retired_buffers.TakeBufferShape('))
        destroy=support.block(text,'void DestroyPresenter(')
        self.assertLess(destroy.index('readonly_buffer_allocations.Close()'),destroy.index('graphics_readonly_buffers.ClearLookup()'))

    def test_actual_draw_buffer_loader_keeps_fresh_fallback_and_requests_cached_memory(self):
        text = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        gfx = support.block(text, 'bool ExecuteVulkanGen5Graphics(')
        loader = support.block(gfx, '    const auto create_guest_buffers =') + ';\n'
        null = support.block((ROOT/'src/executor/ps5_desktop/gen5_null_buffer.h').read_text(),
                             'inline bool IsGen5ReadOnlyNullBuffer(')
        self.execute(self.fixture()+null+r'''
constexpr int ANDROID_LOG_WARN=1;template<class...T>int __android_log_print(T...){return 0;}
struct Gen5ComputeProgramInfo{std::vector<Gen5BufferBinding>buffers;};
unsigned resident_attempts{};
bool BorrowGen5ResidentBuffer(Presenter&,const Gen5BufferBinding&,const Gen5PendingAwareMemory&,NativeBuffer&){
 ++resident_attempts;return false;}
int main(){Presenter presenter;struct{bool native_raster_domain=true;uint64_t vertex_shader_address=1,pixel_shader_address=2;}draw;
 auto pending_memory=memory;auto read_bytes=Read;void*memory_context{};bool actual_cached=true,allocation_ok=true;
 unsigned allocations{};
 auto create_buffer=[&](NativeBuffer&b,VkDeviceSize bytes,VkBufferUsageFlags usage,const void*,
   std::span<const Gen5CompleteUploadRange>ranges,const void*,bool*,size_t limit,bool prefer_cached){
  ++allocations;assert(limit==SIZE_MAX&&bytes==4096&&usage==VK_BUFFER_USAGE_STORAGE_BUFFER_BIT);
  assert(ranges.size()==1&&ranges[0].bytes==bytes);assert(prefer_cached==presenter.graphics_readonly_buffers_diagnostic);
  if(!allocation_ok)return false;
  ++creates;b.buffer=H<VkBuffer>(next++);b.map=new uint8_t[bytes];b.memory=(VkDeviceMemory)b.map;
  b.size=b.capacity=b.allocation_bytes=bytes;b.usage=usage;b.cached_readback=actual_cached;return true;};
''' + loader + r'''
 Gen5ComputeProgramInfo program;program.buffers.push_back(binding());std::vector<NativeBuffer>buffers(1);
 guest_bytes.fill(23);assert(create_guest_buffers("vs",program,buffers));assert(reads==1&&allocations==1&&buffers[0].readonly_pin);
 auto old=buffers[0].buffer;buffers[0]={};assert(create_guest_buffers("vs",program,buffers));
 assert(buffers[0].buffer==old&&reads==1&&allocations==1);
 guest_bytes.back()=99;buffers[0]={};assert(create_guest_buffers("vs",program,buffers));
 assert(reads==2&&allocations==2&&((uint8_t*)buffers[0].map)[4095]==99);
 buffers[0]={};presenter.graphics_readonly_buffers.ClearLookup();actual_cached=false;
 assert(create_guest_buffers("vs",program,buffers));assert(!buffers[0].readonly_pin);private_destroy(buffers[0]);
 accessible=false;assert(!create_guest_buffers("vs",program,buffers));private_destroy(buffers[0]);accessible=true;
 allocation_ok=false;assert(!create_guest_buffers("vs",program,buffers));
 assert(destroys==creates&&resident_attempts==6);
}
''', preamble='')

    def test_full_source_changes_permissions_aliases_and_private_fallback(self):
        self.execute(self.fixture()+r'''
int main(){Presenter p;auto g=binding();guest_bytes.fill(7);auto b=fresh(4096);
 auto original=b.buffer;SealGen5ReadonlyBuffer(p,g,b);assert(b.readonly_pin&&p.graphics_readonly_buffers.LiveOwners()==1);
 NativeBuffer hit;assert(BorrowGen5ReadonlyBuffer(p,g,memory,hit)&&hit.buffer==original&&reads==1);
 // A raw CPU store/physical-alias change affects the fresh authoritative reader.
 guest_bytes[2048]^=1;NativeBuffer miss;assert(!BorrowGen5ReadonlyBuffer(p,g,memory,miss));
 auto newer=fresh(4096);SealGen5ReadonlyBuffer(p,g,newer);assert(newer.readonly_pin&&newer.buffer!=original);
 assert(((uint8_t*)b.map)[2048]==7); // Never mutate an in-flight old version.
 accessible=false;assert(!BorrowGen5ReadonlyBuffer(p,g,memory,miss));accessible=true;
 compare_supported=false;assert(!BorrowGen5ReadonlyBuffer(p,g,memory,miss));compare_supported=true;
 for(int i=0;i<5;++i){auto bad=g;if(i==0)bad.written=true;if(i==1)bad.atomic=true;
  if(i==2)bad.read=false;if(i==3)bad.guest_address=0;if(i==4)bad.guest_address=UINT64_MAX-10;
  assert(!BorrowGen5ReadonlyBuffer(p,bad,memory,miss));}
 p.graphics_pipeline_device_generation=2;assert(!BorrowGen5ReadonlyBuffer(p,g,memory,miss));
 p.graphics_readonly_buffers_diagnostic=false;assert(!BorrowGen5ReadonlyBuffer(p,g,memory,miss));
 b={};hit={};newer={};p.graphics_readonly_buffers.ClearLookup();assert(destroys==creates&&frees==creates);
}
''', preamble='')

    def test_pending_publication_precedes_compare_and_pins_survive_eviction(self):
        self.execute(self.fixture()+r'''
int main(){Presenter p;auto g=binding();guest_bytes.fill(7);auto b=fresh(4096);SealGen5ReadonlyBuffer(p,g,b);
 auto handle=b.buffer;busy.insert((uintptr_t)handle);NativeBuffer hit;
 g_pending_colors.dirty=true;publish_ok=false;
 assert(!BorrowGen5ReadonlyBuffer(p,g,memory,hit)&&compares==0&&publishes==1);
 publish_ok=true;assert(!BorrowGen5ReadonlyBuffer(p,g,memory,hit)&&compares==1&&publishes==2);
 assert(guest_bytes[0]==91&&((uint8_t*)b.map)[0]==7);
 p.graphics_readonly_buffers.ClearLookup();p.graphics_readonly_buffers.TrimIdle();
 assert(!destroys&&p.graphics_readonly_buffers.LiveOwners()==1);
 p.graphics_readonly_buffers=Gen5GraphicsReadonlyBuffers{};
 assert(p.graphics_readonly_buffers.LiveOwners()==1); // Cannot reset the live budget.
 busy.clear();b={};assert(destroys==1&&p.graphics_readonly_buffers.LiveOwners()==0);
 device_alive=false; // All owners gone BEFORE the real VkDevice.
}
''', preamble='')

    def test_actual_draw_cleanup_and_queued_pin_transfer(self):
        text = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        gfx = support.block(text, 'bool ExecuteVulkanGen5Graphics(')
        raw = support.block(gfx, '    const auto destroy_buffer_raw =') + ';\n'
        take = support.block(gfx, '        const auto take_buffer =') + ';\n'
        self.execute(self.fixture()+r'''
struct Owned{std::vector<std::shared_ptr<const void>>readonly_buffer_pins;std::vector<NativeBuffer>buffers;};
int main(){Presenter presenter;auto g=binding();auto b=fresh(4096);SealGen5ReadonlyBuffer(presenter,g,b);
 auto handle=b.buffer;Owned owned;
''' + raw + take + r'''
 busy.insert((uintptr_t)handle);take_buffer(b);assert(!b.buffer&&!b.readonly_pin);
 assert(owned.buffers.empty()&&owned.readonly_buffer_pins.size()==1);
 presenter.graphics_readonly_buffers.ClearLookup();assert(!destroys);
 NativeBuffer none;destroy_buffer_raw(none);assert(!destroys);
 // Failed tail submission must keep these pins while the accepted prefix runs.
 assert(presenter.graphics_readonly_buffers.LiveOwners()==1);
 busy.clear();owned.readonly_buffer_pins.clear();assert(destroys==1);
 auto private_buffer=fresh(128);take_buffer(private_buffer);assert(owned.buffers.size()==1);
 destroy_buffer_raw(owned.buffers[0]);assert(destroys==2);
}
''', preamble='')

    def test_bounds_and_allocation_failure_preserve_caller_and_busy_versions(self):
        self.execute(self.fixture()+r'''
int main(){Presenter p;auto g=binding();auto b=fresh(4096);auto original=b.buffer;
 fail_allocation=true;SealGen5ReadonlyBuffer(p,g,b);
 assert(b.buffer==original&&!b.readonly_pin&&!p.graphics_readonly_buffers.LiveOwners()&&!destroys);
 SealGen5ReadonlyBuffer(p,g,b);assert(b.readonly_pin);
 std::vector<NativeBuffer> pins;pins.push_back(std::move(b));
 for(unsigned i=1;i<64;++i){auto nextg=g;nextg.guest_address+=i*4096;auto q=fresh(4096);
  SealGen5ReadonlyBuffer(p,nextg,q);assert(q.readonly_pin);pins.push_back(std::move(q));}
 assert(p.graphics_readonly_buffers.LiveOwners()==64);
 auto q=fresh(4096);auto nextg=g;nextg.guest_address=999999;
 SealGen5ReadonlyBuffer(p,nextg,q);assert(!q.readonly_pin&&q.buffer);private_destroy(q);
 p.graphics_readonly_buffers.ClearLookup();assert(p.graphics_readonly_buffers.LiveOwners()==64);
 pins.clear();assert(p.graphics_readonly_buffers.LiveOwners()==0&&destroys==creates);
}
''', preamble='')

    def test_scoped_pressure_evicts_only_the_coldest_idle_owner(self):
        self.execute(self.fixture()+r'''
int main(){Presenter p;p.reference_combat_flow=true;auto g=binding();guest_bytes.fill(7);
 std::array<VkBuffer,64> handles{};
 for(unsigned i=0;i<64;++i){auto key=g;key.guest_address+=i*4096;auto b=fresh(4096);
  handles[i]=b.buffer;SealGen5ReadonlyBuffer(p,key,b);assert(b.readonly_pin);}
 assert(p.graphics_readonly_buffers.LiveOwners()==64&&!destroys);
 NativeBuffer hot;assert(BorrowGen5ReadonlyBuffer(p,g,memory,hot));hot={};
 auto key=g;key.guest_address=999999;auto b=fresh(4096);SealGen5ReadonlyBuffer(p,key,b);
 assert(b.readonly_pin&&destroys==1&&p.graphics_readonly_buffers.LiveOwners()==64);
 assert(BorrowGen5ReadonlyBuffer(p,g,memory,hot)&&hot.buffer==handles[0]);hot={};
 key=g;key.guest_address+=4096;NativeBuffer cold;assert(!BorrowGen5ReadonlyBuffer(p,key,memory,cold));
 key.guest_address+=4096;assert(BorrowGen5ReadonlyBuffer(p,key,memory,cold)&&cold.buffer==handles[2]);
 guest_bytes.back()^=1;NativeBuffer changed;assert(!BorrowGen5ReadonlyBuffer(p,g,memory,changed));
 b={};cold={};p.graphics_readonly_buffers.ClearLookup();assert(destroys==creates);
}
''', preamble='')

    def test_scoped_byte_pressure_retains_hot_and_inflight_owners(self):
        self.execute(self.fixture()+r'''
int main(){Presenter p;p.reference_combat_flow=true;auto g=binding();guest_bytes.fill(7);
 NativeBuffer pinned;
 for(unsigned i=0;i<8;++i){auto key=g;key.guest_address+=i*4096;auto b=fresh(4096);
  b.allocation_bytes=Gen5GraphicsReadonlyBuffers::MaxEntryBytes;SealGen5ReadonlyBuffer(p,key,b);
  assert(b.readonly_pin);if(i==0)pinned=b;}
 assert(p.graphics_readonly_buffers.LiveBytes()==Gen5GraphicsReadonlyBuffers::MaxBytes);
 auto key=g;key.guest_address=999999;auto b=fresh(4096);
 b.allocation_bytes=Gen5GraphicsReadonlyBuffers::MaxEntryBytes;SealGen5ReadonlyBuffer(p,key,b);
 assert(b.readonly_pin&&destroys==1&&p.graphics_readonly_buffers.LiveOwners()==8);
 NativeBuffer hit;assert(BorrowGen5ReadonlyBuffer(p,g,memory,hit)&&hit.buffer==pinned.buffer);hit={};
 key=g;key.guest_address+=4096;assert(!BorrowGen5ReadonlyBuffer(p,key,memory,hit));
 key.guest_address+=4096;assert(BorrowGen5ReadonlyBuffer(p,key,memory,hit));hit={};
 assert(!p.graphics_readonly_buffers.TrimForAdmission(0));
 assert(!p.graphics_readonly_buffers.TrimForAdmission(Gen5GraphicsReadonlyBuffers::MaxEntryBytes+1));
 assert(destroys==1);b={};pinned={};p.graphics_readonly_buffers.ClearLookup();assert(destroys==creates);
}
''', preamble='')

    def test_scoped_pressure_never_releases_outstanding_draw_pins(self):
        self.execute(self.fixture()+r'''
int main(){Presenter p;p.reference_combat_flow=true;auto g=binding();std::vector<NativeBuffer> pins;
 for(unsigned i=0;i<64;++i){auto key=g;key.guest_address+=i*4096;auto b=fresh(4096);
  SealGen5ReadonlyBuffer(p,key,b);assert(b.readonly_pin);busy.insert((uintptr_t)b.buffer);pins.push_back(b);}
 auto key=g;key.guest_address=999999;auto b=fresh(4096);auto handle=b.buffer;
 SealGen5ReadonlyBuffer(p,key,b);assert(b.buffer==handle&&!b.readonly_pin&&!destroys);
 assert(p.graphics_readonly_buffers.LiveOwners()==64);private_destroy(b);assert(destroys==1);
 p.graphics_readonly_buffers.ClearLookup();assert(destroys==1);
 busy.clear();pins.clear();assert(destroys==creates&&!p.graphics_readonly_buffers.LiveOwners());
}
''', preamble='')

    def test_ps4_preprocessed_tokens_are_identical(self):
        current = ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp'
        baseline = subprocess.run(['git', 'show', 'HEAD:src/executor/ps5_desktop/vulkan_presenter.cpp'],
                                  cwd=ROOT, capture_output=True, text=True, check=True).stdout
        compiler, env, msvc = support.compiler_command()
        tokens = []
        with tempfile.TemporaryDirectory(prefix='lsx4-geometry-ps4-') as folder:
            cpp = Path(folder)/'compare.cpp'
            for original in (baseline, current.read_text()):
                source = re.sub(r'^\s*#include[^\n]*', '', original, flags=re.M)
                cpp.write_text('#define __ANDROID__ 1\n'+source.replace('__LINE__', 'TEST_LINE'))
                result = subprocess.run(compiler+(['/EP', str(cpp)] if msvc else ['-E', '-P', str(cpp)]),
                    cwd=folder, env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
                tokens.append(re.findall(r'\w+|[^\s]', result.stdout))
        self.assertEqual(tokens[0], tokens[1])

    def test_actual_deferred_drain_holds_readonly_pin_until_real_retirement(self):
        from tests import test_ps5_early_draw_submission_adapter_execution as early
        adapter = early.EarlyDrawSubmissionAdapter()

        source = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        self.execute(adapter.fixture(source)+adapter.setup()+r'''
int main(){
 for(bool prefix:{false,true})for(bool fail_tail:{false,true}){
  Presenter p;setup(p);targets_committed=true;p.early_deferred_submit_diagnostic=prefix;
  enqueue(p,200);enqueue(p,201);unsigned pin_releases=0;
  auto pin=std::shared_ptr<const void>(new int(4),[&](const void*q){assert(!inflight);++pin_releases;delete (const int*)q;});
  p.deferred_draws[0].readonly_buffer_pins.push_back(pin);
  p.deferred_draws[1].readonly_buffer_pins.push_back(pin);pin.reset();
  kick(p);expected_live_owners=2;assert(!pin_releases);
  if(fail_tail){enqueue(p,202);expected_live_owners=3;fail_submit_at=submit_attempts+1;}
  drain_results={VK_SUCCESS};auto result=DrainGen5DeferredDraws(p);
  assert((result==VK_SUCCESS)==!fail_tail);assert(!inflight&&!owners&&pin_releases==1);
 }
}
''', preamble='')


if __name__ == '__main__':
    unittest.main()
