"""Real fresh-upload arena: bounded memory, no overwrite of live draw slices."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_queued_image_cache_execution as images

ROOT=Path(__file__).resolve().parents[1]
HEADER=ROOT/'src/executor/ps5_desktop/gen5_program_upload_arena.h'


class ProgramUploadArena(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute

    def fixture(self):
        return '#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+HEADER.as_posix()+'"\n'+r'''
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
struct Resource {
 unsigned buffer{};void*map{};size_t size{},capacity{},allocation_bytes{},descriptor_offset{};
 std::shared_ptr<const void>readonly_pin;
};
unsigned created{},destroyed{};
struct Destroy {void operator()(Resource&r)const noexcept {
 if(r.map){assert(!r.readonly_pin);delete[] static_cast<uint8_t*>(r.map);++destroyed;}r={};
}};
auto create=[](size_t n,Resource&r){r.buffer=++created;r.map=new uint8_t[n]{};
 r.size=r.capacity=r.allocation_bytes=n;return true;};
using Arena=Gen5ProgramUploadArena<Resource,Destroy,32,2>;
bool upload(Arena&a,const std::vector<uint8_t>&bytes,Resource&out,size_t alignment=8){
 return a.Upload(1,7,bytes,alignment,create,Destroy{},out);
}
'''

    def test_fresh_slices_alignment_capacity_and_no_live_overwrite(self):
        self.execute(self.fixture()+r'''
int main(){Arena arena;assert(arena.Open(1,7));
 std::vector<uint8_t>bytes(8,0x31);std::array<Resource,8>held;
 for(unsigned i=0;i<8;++i){bytes[0]=uint8_t(i);assert(upload(arena,bytes,held[i]));
  assert(held[i].descriptor_offset==(i%4)*8&&held[i].size==8&&held[i].readonly_pin);
  assert(held[i].allocation_bytes==8&&held[i].capacity==8);
 }
 assert(created==2&&arena.stats.allocations==2&&arena.stats.uploads==8);
 Resource rejected;assert(!upload(arena,bytes,rejected));assert(!rejected.buffer);
 for(unsigned i=0;i<8;++i)assert(static_cast<uint8_t*>(held[i].map)[0]==i);
 held[0]={}; // One released slice does NOT make the rest of its chunk reusable.
 assert(!upload(arena,bytes,rejected));assert(!arena.stats.rewinds);
 for(unsigned i=1;i<4;++i)held[i]={};
 bytes[0]=99;assert(upload(arena,bytes,rejected));assert(arena.stats.rewinds==1&&created==2);
 for(unsigned i=4;i<8;++i)assert(static_cast<uint8_t*>(held[i].map)[0]==i);
 arena.Close();assert(!destroyed&&!arena.Open(1,7));
 Resource closed;assert(!upload(arena,bytes,closed));
 rejected={};assert(destroyed==1);for(auto&r:held)r={};assert(destroyed==2);
}
''')

    def test_domain_alignment_oversize_and_failed_creation_are_fail_closed(self):
        self.execute(self.fixture()+r'''
int main(){Arena arena;std::vector<uint8_t>bytes(4,0x61);Resource out;
 assert(!upload(arena,bytes,out)&&!created);assert(!arena.Open(0,7));assert(arena.Open(1,7));
 assert(!arena.Open(2,7)&&!arena.Open(1,8));
 assert(!arena.Upload(2,7,bytes,8,create,Destroy{},out));
 assert(!arena.Upload(1,8,bytes,8,create,Destroy{},out));
 assert(!upload(arena,bytes,out,3)&&!upload(arena,bytes,out,0));
 assert(!upload(arena,std::vector<uint8_t>(33),out)&&!created);
 auto fail=[](size_t n,Resource&r){create(n,r);return false;};
 assert(!arena.Upload(1,7,bytes,8,fail,Destroy{},out));assert(created==1&&destroyed==1&&!out.buffer);
 auto bad=[](size_t n,Resource&r){create(n,r);++r.allocation_bytes;return true;};
 assert(!arena.Upload(1,7,bytes,8,bad,Destroy{},out));assert(created==2&&destroyed==2);
 assert(upload(arena,bytes,out)&&created==3);
 auto original=out.readonly_pin;const auto handle=out.buffer;
 assert(!upload(arena,std::vector<uint8_t>(33),out));assert(out.buffer==handle&&out.readonly_pin==original);
 arena.Close();assert(destroyed==2);out={};assert(destroyed==2);original.reset();assert(destroyed==3);
}
''')

    def test_production_descriptor_uses_slice_offset_and_original_retired_pin_transfer(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        upload=support.block(source,'const auto upload_program_buffer=')
        self.assertIn('LSX4_PS5_PROGRAM_UPLOAD_ARENA',upload)
        self.assertIn('presenter.reference_combat_flow',upload)
        self.assertIn('words.size_bytes()',upload)
        self.assertIn('create_buffer(buffer,words.size_bytes()',upload)
        descriptors=source[source.index('const auto& buffer =\n                            binding.kind == 16u'):]
        self.assertLess(descriptors.index('buffer.descriptor_offset'),descriptors.index('const auto count ='))
        take=support.block(source,'const auto take_buffer = [&](NativeBuffer& buffer) {')
        self.assertIn('owned.readonly_buffer_pins.push_back(std::move(buffer.readonly_pin))',take)
        self.assertIn('buffer = {}; return;',take)
        graphics=source[source.index('bool ExecuteVulkanGen5Graphics('):]
        cleanup=support.block(graphics,'const auto destroy_buffer_raw = [&](NativeBuffer& buffer) {')
        self.assertIn('if (buffer.readonly_pin) { buffer = {}; return; }',cleanup)

    def test_checked_fresh_producer_never_reuses_guest_contents_or_publishes_failed_reads(self):
        self.execute(self.fixture()+r'''
int main(){Arena arena;assert(arena.Open(1,7));Resource first,second,unchanged;
 unsigned reads{};uint8_t guest=19;
 auto reader=[&](std::span<uint8_t>dst){++reads;for(auto&b:dst)b=guest;return true;};
 assert(arena.UploadFresh(1,7,8,8,create,Destroy{},reader,first));
 guest=71;assert(arena.UploadFresh(1,7,8,8,create,Destroy{},reader,second));
 assert(reads==2&&created==1&&first.descriptor_offset==0&&second.descriptor_offset==8);
 for(unsigned i=0;i<8;++i){assert(static_cast<uint8_t*>(first.map)[i]==19);
  assert(static_cast<uint8_t*>(second.map)[i]==71);}
 unchanged=first;auto original_pin=unchanged.readonly_pin;
 auto partial=[&](std::span<uint8_t>dst){++reads;dst[0]=0xee;return false;};
 assert(!arena.UploadFresh(1,7,8,8,create,Destroy{},partial,unchanged));
 assert(unchanged.map==first.map&&unchanged.readonly_pin==original_pin&&arena.stats.uploads==2);
 auto throws=[](std::span<uint8_t>dst)->bool{dst[0]=0xdd;throw 1;};
 assert(!arena.UploadFresh(1,7,8,8,create,Destroy{},throws,unchanged));
 guest=99;Resource third;assert(arena.UploadFresh(1,7,8,8,create,Destroy{},reader,third));
 assert(third.descriptor_offset==16&&reads==4&&arena.stats.bytes==24);
 for(unsigned i=0;i<8;++i)assert(static_cast<uint8_t*>(third.map)[i]==99);
 unsigned invalid_reads=reads;
 assert(!arena.UploadFresh(2,7,8,8,create,Destroy{},reader,unchanged));
 assert(!arena.UploadFresh(1,8,8,8,create,Destroy{},reader,unchanged));
 assert(!arena.UploadFresh(1,7,0,8,create,Destroy{},reader,unchanged));
 assert(!arena.UploadFresh(1,7,33,8,create,Destroy{},reader,unchanged));
 assert(reads==invalid_reads);
 arena.Close();assert(!destroyed);
 first={};second={};third={};unchanged={};original_pin.reset();assert(destroyed==1);
}
''')

    def test_guest_stream_uses_original_reader_only_after_resident_gpu_owner_and_preserves_fallback(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        graphics=source[source.index('bool ExecuteVulkanGen5Graphics('):]
        create=support.block(graphics,'const auto create_guest_buffers =')
        self.assertLess(create.index('BorrowGen5ResidentBuffer'),create.index('UploadFresh'))
        self.assertLess(create.index('UploadFresh'),create.index('BorrowGen5ReadonlyBuffer'))
        fresh=support.block(create,'if (presenter.program_uploads_selected && presenter.reference_combat_flow &&')
        for required in ('LSX4_PS5_FRESH_READONLY_STREAM','Gen5ReadonlyBufferCandidate(guest)',
                'guest.byte_count<=64u*1024u','!presenter.render_capture',
                '!presenter.gpu_validation_scope.Selects','read_bytes(memory_context,guest.guest_address',
                'if (read_attempted) return false;','Gen5InputOrigin::ImmutableHostUpload'):
            self.assertIn(required,create)
        self.assertNotIn('CompareRetained',fresh)
        self.assertNotIn('SealGen5ReadonlyBuffer',fresh)
        pending=support.block(source,'bool Gen5PendingAwareRead(void* const context,')
        self.assertIn('PublishGen5PendingColorsLocked',pending)
        self.assertIn('return memory.read(memory.context, address, out, size);',pending)

    def test_index_stream_keeps_exact_indices_current_snapshot_offset_and_retirement(self):
        self.execute(self.fixture()+r'''
int main(){Arena arena;assert(arena.Open(1,7));Resource a,b;
 std::array<uint16_t,4>first{3,0,65535,7};std::array<uint32_t,2>next{70000,2};
 auto checked=[&](std::span<uint8_t>dst){assert(dst.size()==sizeof(first));
  std::memcpy(dst.data(),first.data(),dst.size());return true;};
 assert(arena.UploadFresh(1,7,sizeof(first),8,create,Destroy{},checked,a));
 auto already_validated=[&](std::span<uint8_t>dst){assert(dst.size()==sizeof(next));
  std::memcpy(dst.data(),next.data(),dst.size());return true;};
 assert(arena.UploadFresh(1,7,sizeof(next),8,create,Destroy{},already_validated,b));
 assert(a.descriptor_offset==0&&b.descriptor_offset==8&&a.buffer==b.buffer);
 assert(!std::memcmp(a.map,first.data(),sizeof(first))&&!std::memcmp(b.map,next.data(),sizeof(next)));
 auto consumer_a=a.readonly_pin,consumer_b=b.readonly_pin;a={};b={};arena.Close();assert(!destroyed);
 consumer_a.reset();assert(!destroyed);consumer_b.reset();assert(destroyed==1);
}
''')
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        graphics=source[source.index('bool ExecuteVulkanGen5Graphics('):]
        streamed=support.block(graphics,'if (presenter.program_uploads_selected && presenter.reference_combat_flow &&\n                draw.native_raster_domain')
        for required in ('draw.index_address && size && size<=64u*1024u',
                'fresh_upload_usage','if (snapshot_indices)',
                'index_snapshot.data()',
                'read_bytes(memory_context,draw.index_address',
                'if (read_attempted && !streamed_index)'):
            self.assertIn(required,streamed)
        self.assertIn('VK_BUFFER_USAGE_STORAGE_BUFFER_BIT\n#if defined(LSX4_PS5_FRESH_INDEX_STREAM)\n        | VK_BUFFER_USAGE_INDEX_BUFFER_BIT',graphics)
        self.assertIn('index_buffer.buffer,\n#if defined(LSX4_PS5_DESKTOP_PATH)\n            index_buffer.descriptor_offset,',graphics)
        self.assertTrue('&pixel_flattened, &pixel_user_data, &index_buffer}) take_buffer(*buffer);' in graphics,
            'The original final-owner buffer transfer must include the index slice')

    def test_actual_queued_fence_must_retire_before_its_slice_pin_can_be_released(self):
        images.QueuedImages().execute(images.QueuedImages().fixture()+'\n#include "'+HEADER.as_posix()+'"\n'+r'''
struct Upload {unsigned buffer{};void*map{};size_t size{},capacity{},allocation_bytes{},descriptor_offset{};
 std::shared_ptr<const void>readonly_pin;};
unsigned freed{};
struct DestroyUpload {std::shared_ptr<State>s;void operator()(Upload&r)const noexcept{
 if(r.map){assert(!s->dead&&!s->accepted&&!s->prefix);delete[] static_cast<uint8_t*>(r.map);++freed;}r={};}};
int main(){auto s=std::make_shared<State>();std::mutex queue;
 Gen5ProgramUploadArena<Upload,DestroyUpload,32,2>arena;assert(arena.Open(1,7));
 auto create=[](size_t n,Upload&r){r.buffer=1;r.map=new uint8_t[n]{};r.capacity=r.size=r.allocation_bytes=n;return true;};
 std::array<uint8_t,8>bytes{1,2,3,4,5,6,7,8};Upload view;
 assert(arena.Upload(1,7,bytes,8,create,DestroyUpload{s},view));
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);assert(p);
 auto producer=p.resolution.Producer();
 auto original_draw_pin=std::move(view.readonly_pin);view={};
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);
 arena.Close();assert(s->accepted&&!freed&&!s->waits);
 // The arena does not wait, poll, mark a producer retired or release this pin.
 assert(producer->AwaitRetirement());assert(s->waits==1&&!freed&&!s->accepted);
 original_draw_pin.reset();assert(freed==1);p.native.reset();s->dead=true;
}
''')


if __name__=='__main__':unittest.main()
