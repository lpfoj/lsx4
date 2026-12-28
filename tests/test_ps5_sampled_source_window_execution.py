"""Exact consumed mip bytes, unchanged full-parent admission and real cache owners."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_shared_sampled_cache_execution as shared
from tests import test_ps5_retained_compare_lease_execution as retained

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / 'src/executor/ps5_desktop'
PREAMBLE = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + (
    NATIVE / 'gen5_sampled_source_window.h').as_posix() + '"\n#include "' + (
    NATIVE / 'gen5_image_upload_cache.h').as_posix() + '"\n#include <cassert>\n'


class SampledSourceWindow(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def runtime(self):
        text = (NATIVE / 'runtime_api.cpp').read_text()
        body = 'template<bool FreshUpload=false>\n'+support.block(text, '    static bool CompareRetainedWindow(')
        body = body.replace('std::memcmp(', 'TrackedCompare(')
        code = retained.RetainedCompareLease().fixture()
        seam = '};\nvoid begin(Model&m)'
        self.assertEqual(code.count(seam), 1)
        return code.replace(seam, body + '\n' + seam, 1)

    def test_real_mip_layout_and_key_domain_are_exact_and_bounded(self):
        self.execute(PREAMBLE + r'''
using namespace Lsx4::Ps5Desktop;
int main(){unsigned useful{};
 for(auto tile:{0u,5u,9u,24u,27u})for(auto bpp:{1u,2u,4u,8u,16u})
 for(auto width:{16u,31u,128u,512u,2048u})for(auto levels:{2u,5u,10u}){
  AgcSampledMipZero mip;
  if(!PlanAgcSampledMipZero(width,width,bpp,levels,tile,mip))continue;
  auto window=Gen5SampledSourceWindow::MipZero(mip,mip.total_bytes);
  auto key=MakeGen5ImageUploadKey(0x10000,tile,width,width,bpp,1,mip.total_bytes,
      size_t(width)*width*bpp,mip);auto old=key;
  if(window){++useful;assert(window.offset+window.bytes<=window.parent_bytes);
   key=window.KeyForView(key);assert(key!=old&&key[8]==2&&old[8]==1);
   for(unsigned i=0;i<16;++i)if(i!=8)assert(key[i]==old[i]);
   assert(!Gen5SampledSourceWindow::MipZero(mip,mip.total_bytes+1));
  }else assert(mip.bytes==mip.total_bytes);
 }
 assert(useful>100);
 AgcSampledMipZero bad{true,100,80,21,16,16};
 assert(!Gen5SampledSourceWindow::MipZero(bad,100));
 bad.bytes=0;assert(!Gen5SampledSourceWindow::MipZero(bad,100));
 bad={};assert(!Gen5SampledSourceWindow::MipZero(bad,100));
}
''')

    def test_window_cache_ignores_only_unconsumed_bytes_and_keeps_full_owners(self):
        self.execute(shared.PREAMBLE + PREAMBLE + r'''
int main(){Cache cache;Key original{},key{};original[8]=1;key[8]=2;
 std::array<uint8_t,16384> fresh{};
 auto pin=adopt(cache,1,key,fresh);const auto charge=cache.LiveBytes();unsigned calls{};
 auto compare=[&](auto source,Gen5MemoryContentProof&){++calls;
  assert(source.data()==pin->Source().data()+8192&&source.size()==4096);
  return !memcmp(source.data(),fresh.data()+8192,4096);};
 assert(cache.FindReadyWindowCompared(key,fresh.size(),11,8192,4096,compare)==pin);
 fresh[0]=1;fresh.back()=2;
 assert(cache.FindReadyWindowCompared(key,fresh.size(),11,8192,4096,compare)==pin);
 assert(!cache.FindReady(key,fresh,11)); // No false full-source certificate.
 for(size_t i=8192;i<12288;++i){fresh[i]^=1;
  assert(!cache.FindReadyWindowCompared(key,fresh.size(),11,8192,4096,compare));fresh[i]^=1;}
 auto before=calls;
 assert(!cache.FindReadyWindowCompared(original,fresh.size(),11,8192,4096,compare));
 assert(!cache.FindReadyWindowCompared(key,fresh.size(),12,8192,4096,compare));
 assert(!cache.FindReadyWindowCompared(key,fresh.size(),11,16384,1,compare));
 assert(!cache.FindReadyWindowCompared(key,fresh.size(),11,SIZE_MAX,1,compare));
 assert(!cache.FindReadyWindowCompared(key,fresh.size(),11,8192,0,compare));
 assert(before==calls&&pin->SourceBytes()==fresh.size()&&cache.LiveBytes()==charge);
 cache.ClearLookup();assert(cache.LiveBytes()==charge&&!destroyed[1]);
 pin.reset();assert(!cache.LiveBytes()&&destroyed[1]==1);
}
''')

    def test_actual_existing_uploader_reads_only_the_planned_complete_mip(self):
        text = (NATIVE / 'vulkan_presenter.cpp').read_text()
        body = support.block(text, 'bool UploadAgcSampledMipZero(')
        self.execute(PREAMBLE + r'''
#include <vector>
using namespace Lsx4::Ps5Desktop;
// Deterministic swizzle double: this verifies the REAL upload boundary, not
// Vulkan execution or the already-tested swizzle equations.
bool TransformGen5GuestImage(bool,std::span<const uint8_t> in,std::span<uint8_t> out,
 uint32_t,uint32_t,uint32_t,uint32_t,bool){
 assert(!in.empty());for(size_t i=0;i<out.size();++i)out[i]=in[i%in.size()];return true;}
''' + body + r'''
int main(){for(auto tile:{0u,5u,9u,24u,27u}){
 AgcSampledMipZero mip;assert(PlanAgcSampledMipZero(512,512,4,10,tile,mip));
 auto window=Gen5SampledSourceWindow::MipZero(mip,mip.total_bytes);assert(window);
 std::vector<uint8_t> parent(mip.total_bytes),first(512*512*4),second(first.size());
 for(size_t i=0;i<parent.size();++i)parent[i]=uint8_t(i*17+i/257);
 assert(UploadAgcSampledMipZero(mip,parent,first,tile,512,512,4));
 for(size_t i=0;i<parent.size();++i)
  if(i<window.offset||i>=window.offset+window.bytes)parent[i]^=0x7f;
 assert(UploadAgcSampledMipZero(mip,parent,second,tile,512,512,4)&&first==second);
 parent[window.offset]^=1;
 assert(UploadAgcSampledMipZero(mip,parent,second,tile,512,512,4)&&first!=second);
}}
''')

    def test_actual_runtime_requires_whole_parent_not_just_a_readable_slice(self):
        self.execute(self.runtime() + r'''
int main(){Model m;begin(m);GpuGuestMemoryContext c;Gen5MemoryContentProof p;
 auto slice=expected(16384).subspan(8192,4096);
 assert(c.CompareRetainedWindow(&c,base,16384,8192,slice,p));
 data[0]=1;data[16383]=2; // Unwatched, unused parent mips.
 assert(c.CompareRetainedWindow(&c,base,16384,8192,slice,p));
 assert(g_ps5_immutable_pages.HandleWriteFault(base+8192));data[8192]=3;
 assert(!c.CompareRetainedWindow(&c,base,16384,8192,slice,p));data[8192]=0;
 assert(c.CompareRetainedWindow(&c,base,16384,8192,slice,p));
 {std::lock_guard l(g_runtime.mutex);assert(g_runtime.mappings.EraseExact(base,data.size(),true));
  g_runtime.mappings.Insert({base+8192,4096,3,"only-slice",true});}
 GpuGuestMemoryContext narrow;
 assert(narrow.CompareRetained(&narrow,base+8192,slice,p));
 assert(!narrow.CompareRetainedWindow(&narrow,base,16384,8192,slice,p));
 assert(!c.CompareRetainedWindow(&c,base,16384,8192,slice,p));
 assert(!narrow.CompareRetainedWindow(&narrow,UINT64_MAX-1,16384,0,slice,p));
 assert(!narrow.CompareRetainedWindow(&narrow,base,16384,16383,slice,p));
 assert(g_ps5_immutable_pages.Disable());}
''')

    def test_actual_full_parent_copy_lease_blocks_replacement_during_dirty_compare(self):
        self.execute(self.runtime() + r'''
int main(){Model m;begin(m);GpuGuestMemoryContext c;Gen5MemoryContentProof p;
 auto slice=expected(16384).subspan(8192,4096);
 assert(c.CompareRetainedWindow(&c,base,16384,8192,slice,p));
 assert(g_ps5_immutable_pages.HandleWriteFault(base+8192));tracking=true;
 bool equal=false;std::thread reader([&]{equal=c.CompareRetainedWindow(&c,base,16384,8192,slice,p);});
 while(!entered)std::this_thread::yield();
 assert(g_runtime.mutex.try_lock());g_runtime.mutex.unlock();
 std::atomic<bool>mutating{},done{};
 std::thread mutation([&]{std::lock_guard l(g_runtime.mutex);mutating=true;
  assert(g_runtime.mappings.EraseExact(base,data.size(),true));data.fill(7);done=true;});
 while(!mutating)std::this_thread::yield();
 std::this_thread::sleep_for(std::chrono::milliseconds(20));assert(!done);
 release_compare=true;reader.join();mutation.join();tracking=false;
 assert(equal&&done&&comparisons==1&&last_compare_bytes==4096);
 assert(g_ps5_immutable_pages.Disable());}
''')

    def test_gpu_overlap_refuses_and_only_a_complete_captured_parent_supplies_bytes(self):
        code = self.runtime().replace(
            'bool CurrentGpuVersionOverlaps(uint64_t,size_t)const{return false;}',
            'bool overlap{};bool CurrentGpuVersionOverlaps(uint64_t,size_t)const{return overlap;}')
        old = 'struct Capture:CapturedProofUnavailable{std::span<const uint8_t>CapturedBytes(uint64_t,size_t){return{};}};'
        self.assertIn(old, code)
        code = code.replace(old, r'''
struct Capture:CapturedProofUnavailable{std::array<uint8_t,16384>bytes{};bool partial{};unsigned calls{};
 std::span<const uint8_t>CapturedBytes(uint64_t a,size_t n){++calls;assert(a==base&&n==bytes.size());
  return partial?std::span<const uint8_t>{}:std::span<const uint8_t>{bytes};}};
''')
        self.execute(code + r'''
int main(){Model m;begin(m);GpuGuestMemoryContext c;Gen5MemoryContentProof p;
 Capture captured;captured.bytes[8192]=19;g_active_submit_resource_snapshot=&captured;
 std::array<uint8_t,4096> value{};value[0]=19;p.session=91;
 assert(c.CompareRetainedWindow(&c,base,16384,8192,value,p)&&!p.session&&captured.calls==1);
 captured.partial=true;
 assert(!c.CompareRetainedWindow(&c,base,16384,8192,value,p));
 captured.partial=false;g_ps5_gpu_outputs.overlap=true;auto before=captured.calls;
 assert(!c.CompareRetainedWindow(&c,base,16384,8192,value,p)&&captured.calls==before);
 g_active_submit_resource_snapshot=nullptr;assert(g_ps5_immutable_pages.Disable());}
''')

    def test_renderer_selection_keys_and_original_full_fallback_are_connected(self):
        text = (NATIVE / 'vulkan_presenter.cpp').read_text()
        loop = support.block(text, '    if (prepare_linear_uploads) for (')
        self.assertIn('compare_sampled_bytes && presenter.resident_attachment_flow', text)
        self.assertIn('compare_sampled_window && shared_candidate && retain_sampled', loop)
        self.assertIn('source_window.KeyForView(upload_key)', loop)
        self.assertIn('source_window && upload_key[8] == 2u', loop)
        self.assertIn('cache.FindReadyWindowCompared(', loop)
        self.assertIn('native.guest_size, source_window.offset, expected, proof', loop)
        self.assertLess(loop.index('PublishGen5PendingColorsLocked('), loop.index('cache.FindReadyWindowCompared('))
        self.assertIn('AcquireExact(native.guest_size)', loop)
        self.assertIn('read_bytes(memory_context, guest.guest_address, data, size)', loop)
        self.assertIn('UploadAgcSampledMipZero(native.sampled_mip_zero, source, linear,', loop)
        self.assertIn('retained_sampled_source_bytes += native.guest_size', loop)
        runtime = (NATIVE / 'runtime_api.cpp').read_text()
        resolver = support.block(runtime, 'VulkanGen5CompareRetainedWindow ResolveVulkanGen5CompareRetainedWindow(')
        self.assertIn('read == &GpuGuestMemoryContext::Read', resolver)
        body = support.block(runtime, '    static bool CompareRetainedWindow(')
        self.assertIn('mappings.Find(parent_address, parent_bytes, LSX4_PS5_GUEST_READ)', body)
        self.assertIn('CurrentGpuVersionOverlaps(parent_address, parent_bytes)', body)
        self.assertIn('CapturedBytes(parent_address, parent_bytes)', body)
        self.assertNotIn('ArmPage', body)


if __name__ == '__main__':
    unittest.main()
