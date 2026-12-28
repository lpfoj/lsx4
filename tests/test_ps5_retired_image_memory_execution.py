"""Execute the actual bounded backing allocator and production PFN wrappers."""
from pathlib import Path
import hashlib
import json
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'src/executor/ps5_desktop'


def before_r72_presenter(source):
    """Reverse ONLY this experiment; frozen R71 SHA must still match exactly."""
    if b'gen5_direct_depth_staging.h' in source:
        from tests.test_ps5_direct_depth_staging_execution import before_r73_presenter
        source = before_r73_presenter(source)
    old = source
    def remove(chunk):
        nonlocal old
        chunk = chunk.encode()
        assert old.count(chunk) == 1
        old = old.replace(chunk, b'')
    remove('#include "executor/ps5_desktop/gen5_retired_image_memory.h"\n')
    text = old.decode()
    remove(text[text.index('Gen5RetiredImageMemory g_gen5_retired_image_memory;'):
                text.index('// A fault-side download has a private command pool')])
    remove('    PFN_vkGetImageMemoryRequirements2 image_backing_requirements{};\n'
           '    bool image_backing_selected{};\n')
    remove('    // Stop retention before the original freeze/drain releases late owners.\n'
           '    // Already-idle memory has no image/GPU owner and can be freed immediately.\n'
           '    g_gen5_retired_image_memory.Close(presenter.device, presenter.graphics_pipeline_device_generation);\n')
    remove('#if defined(LSX4_PS5_DESKTOP_PATH)\n'
           '        if (g_gen5_retired_image_memory.DeviceHasOwners(presenter.device)) {\n'
           '            __android_log_print(ANDROID_LOG_ERROR, "LSX4-PS5-GFX", "image-backing outstanding owner at device close");\n'
           '            LSX4_MARK_PRESENTER_FAILED(presenter);\n'
           '            return; // Keep the actual device alive; never abandon a late owner.\n'
           '        }\n#endif\n')
    remove('    // Optional core1.1 command ONLY on the actually negotiated API. An old\n'
           '    // Vulkan driver keeps the original allocation route, not guessed support.\n'
           '    if (negotiated_api_version >= VK_API_VERSION_1_1)\n'
           '        presenter.image_backing_requirements = reinterpret_cast<PFN_vkGetImageMemoryRequirements2>(\n'
           '            vkGetDeviceProcAddr(presenter.device, "vkGetImageMemoryRequirements2"));\n')
    text = old.decode()
    begin = text.index('        presenter.image_backing_selected = frame_budget.Qualified() &&')
    end = text.index('        if(frame_budget.Qualified())', begin)
    remove(text[begin:end])
    text = old.decode()
    begin = text.index('#if defined(LSX4_PS5_DESKTOP_PATH)\n            result = Gen5AllocateRetiredImageMemory(')
    end = text.index('#endif\n', begin) + len('#endif\n')
    block = text[begin:end]
    previous = block.split('#else\n', 1)[1].removesuffix('#endif\n')
    assert old.count(block.encode()) == 1
    old = old.replace(block.encode(), previous.encode())
    text = old.decode()
    remove(support.block(text, '            if (presenter.image_backing_selected) {') + '\n')
    return old


def preamble():
    header = (BASE / 'gen5_retired_image_memory.h').read_text().replace(
        '#include <vulkan/vulkan.h>', '#include "' +
        (ROOT / 'externals/vulkan-headers/include/vulkan/vulkan.h').as_posix() + '"')
    presenter = (BASE / 'vulkan_presenter.cpp').read_text()
    wrappers = '\n'.join(support.block(presenter, name) for name in (
        'PFN_vkFreeMemory Gen5RawFreeMemory(', 'PFN_vkDestroyImage Gen5RawDestroyImage(',
        'void VKAPI_CALL Gen5ReleaseImageBackingImage(', 'void VKAPI_CALL Gen5ReleaseImageBackingMemory('))
    return '#define LSX4_PS5_DESKTOP_PATH 1\n' + header + r'''
#include <cassert>
#include <cstdlib>
#include <new>
#include <thread>
#include <unordered_set>
using namespace Lsx4::Ps5Desktop;
bool fail_new{};
void* operator new(size_t n){if(fail_new){fail_new=false;throw std::bad_alloc();}
 if(auto*p=std::malloc(n?n:1))return p;throw std::bad_alloc();}
void operator delete(void*p)noexcept{std::free(p);}void operator delete(void*p,size_t)noexcept{std::free(p);}
template<class T>T handle(uintptr_t n){return reinterpret_cast<T>(n);}
const auto dev=handle<VkDevice>(7);
Gen5RetiredImageMemory g_gen5_retired_image_memory;
unsigned allocations{},frees{},destroys{},queries{},binds{},next_handle=1000;
VkResult allocation_error=VK_SUCCESS,bind_error=VK_SUCCESS;
bool requires_dedicated{},prefers_dedicated{},mismatch{};
VkMemoryRequirements req{4096,256,4};
std::unordered_set<VkDeviceMemory> freed;
void(*on_free)(){};
void VKAPI_CALL RawFree(VkDevice d,VkDeviceMemory m,const VkAllocationCallbacks*){
 assert(d==dev&&m);assert(freed.insert(m).second);++frees;if(on_free)on_free();}
void VKAPI_CALL RawDestroy(VkDevice d,VkImage i,const VkAllocationCallbacks*){assert(d==dev&&i);++destroys;}
VkResult VKAPI_CALL Allocate(VkDevice d,const VkMemoryAllocateInfo*a,const VkAllocationCallbacks*,VkDeviceMemory*m){
 assert(d==dev&&a);++allocations;if(allocation_error)return std::exchange(allocation_error,VK_SUCCESS);
 *m=handle<VkDeviceMemory>(++next_handle);return VK_SUCCESS;}
VkResult VKAPI_CALL Bind(VkDevice d,VkImage i,VkDeviceMemory m,VkDeviceSize offset){
 assert(d==dev&&i&&m&&!offset&&!freed.contains(m));++binds;return std::exchange(bind_error,VK_SUCCESS);}
void VKAPI_CALL Query(VkDevice d,const VkImageMemoryRequirementsInfo2*q,VkMemoryRequirements2*r){
 assert(d==dev&&q&&q->image&&r->pNext);++queries;r->memoryRequirements=req;
 if(mismatch)++r->memoryRequirements.size;
 auto*p=static_cast<VkMemoryDedicatedRequirements*>(r->pNext);
 p->requiresDedicatedAllocation=requires_dedicated;p->prefersDedicatedAllocation=prefers_dedicated;}
struct Dispatch {PFN_vkFreeMemory vkFreeMemory=RawFree;PFN_vkDestroyImage vkDestroyImage=RawDestroy;}g_driver_dispatch;
''' + wrappers + r'''
const VkImageCreateInfo image_info{VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,nullptr,0,VK_IMAGE_TYPE_2D,
 VK_FORMAT_R8G8B8A8_UNORM,{16,16,1},1,1,VK_SAMPLE_COUNT_1_BIT,VK_IMAGE_TILING_OPTIMAL,
 VK_IMAGE_USAGE_SAMPLED_BIT,VK_SHARING_MODE_EXCLUSIVE,0,nullptr,VK_IMAGE_LAYOUT_UNDEFINED};
VkDeviceMemory make(unsigned image,bool selected=true,PFN_vkGetImageMemoryRequirements2 query=Query){
 VkDeviceMemory m{};const VkMemoryAllocateInfo a{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,nullptr,req.size,2};
 assert(Gen5AllocateRetiredImageMemory(g_gen5_retired_image_memory,dev,11,selected,query,image_info,
  handle<VkImage>(image),req,a,Allocate,Bind,RawFree,m)==VK_SUCCESS);return m;}
void release(unsigned i,VkDeviceMemory m){Gen5ReleaseImageBackingImage(dev,handle<VkImage>(i),nullptr);
 Gen5ReleaseImageBackingMemory(dev,m,nullptr);}
void open(){assert(g_gen5_retired_image_memory.Open(dev,11,RawDestroy,RawFree));}
void close(){g_gen5_retired_image_memory.Close(dev,11);assert(!g_gen5_retired_image_memory.DeviceHasOwners(dev));}
'''


class RetiredImageMemory(unittest.TestCase):
    def execute(self, source):
        compiler, env, msvc = support.compiler_command()
        includes = str(ROOT / 'externals/vulkan-headers/include')
        compiler += ['/I' + includes] if msvc else ['-I', includes]
        source = r'''
#ifdef NDEBUG
#error These execution checks require active assertions
#endif
#ifdef _WIN32
#include <stdlib.h>
namespace{struct ErrorMode{ErrorMode(){_set_error_mode(_OUT_TO_STDERR);}}error_mode;}
#endif
''' + source
        with tempfile.TemporaryDirectory(prefix='lsx4-image-backing-') as directory:
            cpp, exe = Path(directory)/'test.cpp', Path(directory)/'test.exe'
            cpp.write_text(source)
            args = [str(cpp), '/Fe:'+str(exe)] if msvc else [str(cpp), '-o', str(exe)]
            result = subprocess.run(compiler+args, env=env, cwd=directory,
                                    capture_output=True, text=True, timeout=90)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            result = subprocess.run([str(exe)], cwd=directory, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)

    def test_actual_destroy_then_actual_free_and_different_image_shape_rebind(self):
        self.execute(preamble() + r'''
int main(){open();auto a=make(1);assert(allocations==1);
 assert(!g_gen5_retired_image_memory.Take(dev,11,req.size,2));
 auto ticket=g_gen5_retired_image_memory.BeforeDestroy(dev,handle<VkImage>(1),nullptr);
 assert(ticket.sequence&&!g_gen5_retired_image_memory.Take(dev,11,req.size,2));
 Gen5ReleaseImageBackingImage(dev,handle<VkImage>(1),nullptr);assert(destroys==1);
 assert(!g_gen5_retired_image_memory.Take(dev,11,req.size,2));
 Gen5ReleaseImageBackingMemory(dev,a,nullptr);assert(!frees);
 auto b=make(2);assert(a==b&&allocations==1&&binds==2);
 g_gen5_retired_image_memory.AfterDestroy(ticket); // Old ticket cannot destroy new owner.
 assert(g_gen5_retired_image_memory.DeviceHasOwners(dev));release(2,b);close();assert(frees==1);
}
''')

    def test_free_before_destroy_never_recycles_and_unknown_is_direct(self):
        self.execute(preamble() + r'''
int main(){open();auto a=make(1);Gen5ReleaseImageBackingMemory(dev,a,nullptr);assert(frees==1);
 Gen5ReleaseImageBackingImage(dev,handle<VkImage>(1),nullptr);auto b=make(2);assert(a!=b);
 release(2,b);auto unknown=handle<VkDeviceMemory>(999999);Gen5ReleaseImageBackingMemory(dev,unknown,nullptr);
 assert(frees==2);close();assert(frees==3);}
''')

    def test_exact_size_type_generation_and_real_close_late_owner(self):
        self.execute(preamble() + r'''
int main(){open();auto a=make(1);release(1,a);
 assert(!g_gen5_retired_image_memory.Take(dev,12,4096,2));
 assert(!g_gen5_retired_image_memory.Take(dev,11,4096,1));
 assert(!g_gen5_retired_image_memory.Take(dev,11,2048,2));
 auto b=make(2);assert(b==a);g_gen5_retired_image_memory.Close(dev,11);
 assert(g_gen5_retired_image_memory.DeviceHasOwners(dev)&&!frees);
 assert(!g_gen5_retired_image_memory.Open(dev,12,RawDestroy,RawFree));
 release(2,b);assert(frees==1&&!g_gen5_retired_image_memory.Intercepts());
 assert(g_gen5_retired_image_memory.Open(dev,12,RawDestroy,RawFree));
 g_gen5_retired_image_memory.Close(dev,11);assert(g_gen5_retired_image_memory.Snapshot().open);
 g_gen5_retired_image_memory.Close(dev,12);}
''')

    def test_unavailable_capability_dedicated_mismatch_and_off_fall_back(self):
        self.execute(preamble() + r'''
int main(){open();auto a=make(1,false);release(1,a);assert(!queries&&frees==1);
 a=make(2,true,nullptr);release(2,a);assert(!queries&&frees==2);
 requires_dedicated=true;a=make(3);release(3,a);requires_dedicated=false;
 prefers_dedicated=true;a=make(4);release(4,a);prefers_dedicated=false;
 mismatch=true;a=make(5);release(5,a);mismatch=false;
 assert(frees==5&&!g_gen5_retired_image_memory.Snapshot().registered);close();}
''')

    def test_rebind_failure_fresh_fallback_and_allocation_failure(self):
        self.execute(preamble() + r'''
int main(){open();auto a=make(1);release(1,a);bind_error=VK_ERROR_OUT_OF_DEVICE_MEMORY;
 auto b=make(2);assert(a!=b&&allocations==2&&frees==1&&binds==3);release(2,b);close();
 VkDeviceMemory m{};const VkMemoryAllocateInfo info{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,nullptr,4096,2};
 auto before=binds;allocation_error=VK_ERROR_OUT_OF_DEVICE_MEMORY;
 assert(Gen5AllocateRetiredImageMemory(g_gen5_retired_image_memory,dev,11,false,nullptr,image_info,
  handle<VkImage>(3),req,info,Allocate,Bind,RawFree,m)==VK_ERROR_OUT_OF_DEVICE_MEMORY);
 assert(binds==before&&!m);}
''')

    def test_bounded_idle_eviction_and_no_driver_calls_under_mutex(self):
        self.execute(preamble() + r'''
void reenter(){(void)g_gen5_retired_image_memory.Snapshot();}
int main(){open();on_free=reenter;
 for(unsigned i=1;i<=140;++i){req.size=4096*i;auto a=make(i);release(i,a);}
 auto s=g_gen5_retired_image_memory.Snapshot();assert(s.idle_entries==128&&s.evictions==12);
 assert(s.idle_bytes<=Gen5RetiredImageMemory::ByteLimit&&frees==12);close();assert(frees==140);}
''')

    def test_metadata_oom_has_original_free_and_callbacks_no_retention(self):
        self.execute(preamble() + r'''
int main(){open();fail_new=true;auto a=make(1);assert(!g_gen5_retired_image_memory.Snapshot().registered);
 release(1,a);assert(frees==1);auto b=make(2);Gen5ReleaseImageBackingImage(dev,handle<VkImage>(2),nullptr);
 VkAllocationCallbacks callbacks{};Gen5ReleaseImageBackingMemory(dev,b,&callbacks);assert(frees==2);close();}
''')

    def test_owner_limit_and_byte_limit_are_independent_and_bounded(self):
        self.execute(preamble() + r'''
int main(){open();std::array<VkDeviceMemory,2050> live{};
 for(unsigned i=0;i<live.size();++i)live[i]=make(i+1);
 assert(g_gen5_retired_image_memory.Snapshot().live_entries==2048);
 for(unsigned i=0;i<live.size();++i)release(i+1,live[i]);
 assert(g_gen5_retired_image_memory.Snapshot().live_entries==0);close();assert(frees==live.size());
 assert(g_gen5_retired_image_memory.Open(dev,11,RawDestroy,RawFree));
 req.size=Gen5RetiredImageMemory::BlockLimit;auto a=make(3000),b=make(3001),c=make(3002);
 release(3000,a);release(3001,b);release(3002,c);
 auto s=g_gen5_retired_image_memory.Snapshot();assert(s.idle_bytes==Gen5RetiredImageMemory::ByteLimit);
 assert(s.idle_entries==2&&s.evictions==1);close();assert(frees==2053);}
''')

    def test_device_lost_does_not_retry_bind_and_unknown_generation_not_tracked(self):
        self.execute(preamble() + r'''
int main(){open();auto a=make(1);release(1,a);
 VkDeviceMemory b{};const VkMemoryAllocateInfo info{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,nullptr,4096,2};
 bind_error=VK_ERROR_DEVICE_LOST;
 assert(Gen5AllocateRetiredImageMemory(g_gen5_retired_image_memory,dev,11,true,Query,image_info,
  handle<VkImage>(2),req,info,Allocate,Bind,RawFree,b)==VK_ERROR_DEVICE_LOST);
 assert(a==b&&allocations==1&&binds==2&&!g_gen5_retired_image_memory.DeviceHasOwners(dev));
 release(2,b);assert(frees==1);close();}
''')

    def test_presenter_gate_and_original_retirement_are_required(self):
        text = (BASE / 'vulkan_presenter.cpp').read_text()
        self.assertIn('frame_budget.Qualified() &&\n            presenter.image_backing_requirements && presenter.reference_combat_flow &&', text)
        self.assertIn('Ps5TitleScopedDiagnosticEnabled("diag-ps5-retired-image-memory-scoped")', text)
        self.assertIn('if (negotiated_api_version >= VK_API_VERSION_1_1)', text)
        self.assertIn('#define vkDestroyImage Gen5ReleaseImageBackingImage', text)
        self.assertIn('#define vkFreeMemory Gen5ReleaseImageBackingMemory', text)
        close = support.block(text, 'void DestroyPresenter(')
        self.assertLess(close.index('g_gen5_retired_image_memory.Close('), close.index('WaitForPresenterDeviceRetirement('))
        self.assertLess(close.index('g_gen5_retired_image_memory.DeviceHasOwners('), close.index('vkDestroyDevice('))
        self.assertIn('Gen5AllocateRetiredImageMemory(g_gen5_retired_image_memory', text)

    def test_exact_immediate_r71_ps4_tokens_and_header_absent(self):
        from tests.test_ps5_gpu_content_ps4_isolation_execution import GpuContentPs4Isolation
        source = (BASE / 'vulkan_presenter.cpp').read_bytes()
        old = before_r72_presenter(source)
        manifest = Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-sons-r71-20261028/source-inputs-after.json')
        expected = json.loads(manifest.read_text())['src/executor/ps5_desktop/vulkan_presenter.cpp']
        self.assertEqual(hashlib.sha256(old).hexdigest(), expected)
        pp = GpuContentPs4Isolation()
        self.assertEqual(pp.preprocess(old.decode()), pp.preprocess(source.decode()))
        header = (BASE / 'gen5_retired_image_memory.h').read_text()
        self.assertEqual(pp.preprocess(header), [])


if __name__ == '__main__':
    unittest.main()
