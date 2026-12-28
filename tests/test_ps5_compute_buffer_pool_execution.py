"""Compute allocation reuse retains exact initialization and retired ownership."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
ROOT=Path(__file__).resolve().parents[1]
class ComputePool(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_larger_reuse_current_ranges_and_zero_tail(self):
        folder=ROOT/'src/executor/ps5_desktop'
        self.execute(''.join('#include "'+(folder/h).as_posix()+'"\n' for h in
            ('gen5_retired_resource_pool.h','gen5_upload_initialization.h'))+r'''
#include <array>
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
int main(){
 using Key=std::array<uint64_t,3>;struct R{unsigned handle{};size_t size{},capacity{};std::vector<uint8_t> map;};
 Gen5RetiredResourcePool<Key,R> pool(1024,4);unsigned dead=0;
 auto destroy=[&](R& r){assert(r.handle);++dead;r={};};
 R large{1,64,64,std::vector<uint8_t>(64,0xfa)},out;
 assert(!pool.Return(Key{64,3,1},large,64,false,destroy));
 assert(pool.Return(Key{64,3,1},large,64,true,destroy));
 for(Key wrong:{Key{32,7,1},Key{32,3,0},Key{65,3,1}})
  assert(!pool.TakeCompatible([&](const Key& k){return k[0]>=wrong[0]&&k[1]==wrong[1]&&k[2]==wrong[2];},out));
 assert(pool.TakeCompatible([](const Key& k){return k[0]>=20&&k[1]==3&&k[2]==1;},out));
 out.size=20;const std::array<uint8_t,17> current{};
 assert(InitializeGen5MappedUpload(std::span(out.map).first(out.size),current.size(),current.data(),{},true));
 for(size_t i=0;i<20;++i)assert(out.map[i]==0); // current payload and allocation tail initialized
 assert(out.map[20]==0xfa); // old capacity is not in any descriptor range
 const std::array<Gen5CompleteUploadRange,1> complete{{{0,20}}};
 std::fill(out.map.begin(),out.map.end(),0x93);
 assert(InitializeGen5MappedUpload(std::span(out.map).first(out.size),20,nullptr,complete,true));
 // Complete-upload promise does not establish contents: the caller MUST still read all bytes.
 std::vector<uint8_t> fresh(20,0x16);std::memcpy(out.map.data(),fresh.data(),fresh.size());
 assert(std::equal(fresh.begin(),fresh.end(),out.map.begin()));
 assert(pool.Return(Key{out.capacity,3,1},out,64,true,destroy));
 pool.Clear(destroy);assert(dead==1);
}
''')
    def test_production_no_content_or_early_retirement_shortcuts(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body=execution.block(text,'bool ExecuteVulkanGen5ComputeImages(')
        destroy=body[body.index('const auto destroy_buffer ='):body.index('const auto cleanup =')]
        self.assertIn('images_retired && images_cacheable',destroy)
        self.assertIn('!presenter.permanently_failed',destroy)
        create=body[body.index('const auto create_host_buffer ='):body.index('const auto guest_image_size =')]
        for guard in ('key[0]>=requested_size','key[1]==usage','key[2]==prefer_cached',
                      'buffer.size=requested_size;','return initialize();',
                      'InitializeGen5MappedUpload(', 'deferred_staging->Initialize(',
                      'buffer.capacity=buffer.size;', 'buffer.allocation_bytes=requirements.size;'):
            self.assertIn(guard,create)
        self.assertIn('!read_bytes(',body)
        self.assertIn('snapshot.ReadAll(',body)
        self.assertLess(body.index('SubmitCommandBuffersAndRetire('),body.index('images_retired = true;'))
        self.assertIn('images_cacheable = copied;',body)
        teardown=execution.block(text,'void DestroyPresenter(')
        self.assertLess(teardown.index('WaitForPresenterDeviceRetirement('),teardown.index('retired_compute_buffers.Clear('))
    def test_buffer_only_pipeline_full_reads_and_postpublication_return(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body=execution.block(text,'bool ExecuteVulkanGen5ComputeBuffers(')
        for gate in ('batch_buffer_readback && presenter.compute_buffer_pool_diagnostic',
                     'buffers_retired && buffers_cacheable', '!presenter.permanently_failed',
                     'key[0]>=current_size', 'key[1]==host.usage','key[2]==host.prefer_cached',
                     'host.size=current_size;', 'InitializeGen5MappedUpload(',
                     'initial_data == nullptr && (read || written) &&', '!read_bytes(',
                     'host.prefer_cached=written||(reuse_compute_buffers&&cpu_readback)'):
            self.assertIn(gate,body)
        self.assertLess(body.index('SubmitCommandBuffersAndRetire('),body.index('buffers_retired=true;'))
        self.assertLess(body.index('write_bytes('),body.index('buffers_cacheable=copied;'))
        self.assertLess(body.index('presenter.gds.PublishRetired('),body.index('buffers_cacheable=copied;'))
        self.assertIn('false, false, nullptr, true)',body)
if __name__=='__main__':unittest.main()
