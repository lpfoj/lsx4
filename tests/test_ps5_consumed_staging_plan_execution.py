"""Execute the separate consumed-span contract; no presenter/device wiring."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
HEADERS = ROOT / 'src/executor/ps5_desktop'


class ConsumedStagingPlan(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def prefix(self, *extra):
        return ''.join('#include "' + (HEADERS / h).as_posix() + '"\n' for h in
                       ('gen5_consumed_staging_plan.h',) + extra) + r'''
#include <array>
#include <cassert>
#include <limits>
using namespace Lsx4::Ps5Desktop;
Gen5UnusedSampledStagingProof Good(size_t linear=64) {
 Gen5UnusedSampledStagingProof p;
 p.selected=p.native_image=p.retained_hit=p.retained_image_owned=true;
 p.same_device=p.full_fresh_source_compared=p.guest_read=p.color_only=true;
 p.guest_bytes=p.fresh_source_bytes=128;p.linear_bytes=linear;
 return p;
}
'''

    def test_mixed_terminal_states_gaps_tails_and_no_cpu_retirement_authority(self):
        self.execute(self.prefix() + r'''
int main() {
 using State=Gen5StagingSpanState;using Kind=Gen5StagingConsumerKind;
 constexpr Gen5CompleteUploadRange cpu{16,19},gpu{256,128},unused{512,64},table{768,12};
 const std::array spans{cpu,gpu,unused,table};
 const std::array<Gen5StagingConsumer,3> reads{{{cpu,Kind::CpuRead},
     {gpu,Kind::TransferRead},{table,Kind::StorageDescriptorRead}}};
 for(bool optimize:{false,true}) {
  std::vector<uint8_t> storage(1040,0xD7),expected=storage;
  std::span<uint8_t> bytes{storage.data()+8,1024};
  Gen5ConsumedStagingPlan plan;
  assert(!plan.ReadyForTransfer());assert(!plan.CpuInitializationComplete(cpu));
  assert(plan.Initialize(bytes,1019,spans,reads,optimize));
  for(size_t i=0;i<bytes.size();++i){bool producer=false;
   for(auto r:spans)producer|=i>=r.offset&&i-r.offset<r.bytes;
   assert(bytes[i]==(producer&&optimize?0xD7:0));
  }
  // A failed CPU read may have touched bytes, but never completes its range.
  bytes[cpu.offset]=0x19;assert(!plan.ReadyForTransfer());
  assert(!plan.CompleteCpu({cpu.offset,cpu.bytes-1}));
  assert(!plan.CompleteCpu({SIZE_MAX,4}));
  std::fill_n(bytes.data()+cpu.offset,cpu.bytes,0x31);
  assert(plan.CompleteCpu(cpu));assert(!plan.CompleteCpu(cpu));
  assert(plan.CpuInitializationComplete(cpu));
  assert(!plan.RecordGpu(gpu,31,true));assert(!plan.RecordGpu(gpu,32,false));
  assert(!plan.RecordGpu({gpu.offset+1,gpu.bytes},32,true));
  assert(plan.RecordGpu(gpu,32,true));assert(!plan.RecordGpu(gpu,32,true));
  assert(plan.State(gpu)==State::GpuComplete);
  assert(!plan.CpuInitializationComplete(gpu));
  assert(!plan.RequireConsumer(gpu,Kind::CpuRead));
  assert(!plan.RequireConsumer(gpu,Kind::StorageDescriptorRead));
  assert(plan.RequireConsumer(gpu,Kind::TransferRead));
  assert(!plan.DeclareUnused(unused,{}));
  if(optimize){assert(plan.DeclareUnused(unused,Good()));
   assert(plan.State(unused)==State::UnusedNoConsumers);
   assert(!plan.CpuInitializationComplete(unused));
  }else{assert(!plan.DeclareUnused(unused,Good()));
   std::memset(bytes.data()+unused.offset,0,unused.bytes);
   assert(plan.CompleteCpu(unused));
  }
  std::fill_n(bytes.data()+table.offset,table.bytes,0x43);
  assert(!plan.RecordGpu(table,3,true)); // only transfer dependency is proven
  assert(plan.CompleteCpu(table));assert(plan.ReadyForTransfer());
  assert(plan.CpuInitializationComplete({0,16})); // initialized null/gap
  assert(plan.CpuInitializationComplete({1019,5})); // allocation tail
  assert(!plan.CpuInitializationComplete({1024,1}));
  assert(!plan.CpuInitializationComplete({0,0}));
  auto before=storage;assert(!plan.Initialize(bytes,1019,spans,reads,optimize));
  assert(storage==before);
  // Simulated ordered full GPU producer. A real fence still grants no new
  // authority through this initialization-only ledger.
  std::fill_n(bytes.data()+gpu.offset,gpu.bytes,0x52);
  bool actually_retired=true;(void)actually_retired;
  assert(!plan.CpuInitializationComplete(gpu));
  for(size_t i=0;i<1024;++i){uint8_t wanted=0;
   if(i>=cpu.offset&&i-cpu.offset<cpu.bytes)wanted=0x31;
   if(i>=gpu.offset&&i-gpu.offset<gpu.bytes)wanted=0x52;
   if(i>=unused.offset&&i-unused.offset<unused.bytes&&optimize)wanted=0xD7;
   if(i>=table.offset&&i-table.offset<table.bytes)wanted=0x43;
   expected[8+i]=wanted;
  }
  assert(storage==expected); // includes both guards, gaps and output-only bytes
 }
 // Minimum four-byte allocation tail is never an implicit producer.
 std::array<uint8_t,4> tiny{1,2,3,4};Gen5ConsumedStagingPlan p;
 assert(p.Initialize(tiny,0,{}, {},true));assert(p.ReadyForTransfer());
 assert((tiny==std::array<uint8_t,4>{}));
}
''')

    def test_explicit_proof_observers_and_whole_actual_helper_descriptor_aliases(self):
        self.execute(self.prefix('gen5_color_retile_plan.h') + r'''
int main() {
 using Kind=Gen5StagingConsumerKind;constexpr Gen5CompleteUploadRange r{256,64};
 const std::array spans{r};
 for(unsigned bad=0;bad<21;++bad){
  std::array<uint8_t,512> bytes;bytes.fill(0xB9);Gen5ConsumedStagingPlan p;
  assert(p.Initialize(bytes,512,spans,{},true));auto proof=Good();
  switch(bad){
   case 0:proof.selected=false;break;case 1:proof.native_image=false;break;
   case 2:proof.retained_hit=false;break;case 3:proof.retained_image_owned=false;break;
   case 4:proof.same_device=false;break;case 5:proof.full_fresh_source_compared=false;break;
   case 6:proof.guest_read=false;break;case 7:proof.guest_written=true;break;
   case 8:proof.guest_atomic=true;break;case 9:proof.color_only=false;break;
   case 10:proof.render_capture=true;break;case 11:proof.graphics_instrumentation=true;break;
   case 12:proof.image_input_observer=true;break;case 13:proof.depth_observer=true;break;
   case 14:proof.guest_bytes=0;break;case 15:--proof.fresh_source_bytes;break;
   case 16:++proof.fresh_source_bytes;break;case 17:--proof.linear_bytes;break;
   case 18:++proof.linear_bytes;break;case 19:proof.fresh_source_bytes=SIZE_MAX;break;
   case 20:proof.linear_bytes=SIZE_MAX;break;
  }
  auto before=bytes;assert(!p.DeclareUnused(r,proof));assert(bytes==before);
  assert(!p.ReadyForTransfer()); // failure must use old zero/CPU completion
  std::memset(bytes.data()+r.offset,0,r.bytes);assert(p.CompleteCpu(r));
  assert(p.ReadyForTransfer());assert(p.CpuInitializationComplete(r));
 }
 // Preserve first-128 actual CPU image-input observers, not generic logs.
 for(unsigned ordinal=0;ordinal<130;++ordinal){
  std::array<uint8_t,512> bytes;bytes.fill(0xB9);Gen5ConsumedStagingPlan p;
  assert(p.Initialize(bytes,512,spans,{},true));auto proof=Good();
  proof.image_input_observer=ordinal<128;
  if(ordinal<128){assert(p.RequireConsumer(r,Kind::CpuRead));
   assert(!p.DeclareUnused(r,proof));std::memset(bytes.data()+256,0,64);
   assert(p.CompleteCpu(r));assert(p.CpuInitializationComplete(r));
  }else{assert(p.DeclareUnused(r,proof));assert(bytes[256]==0xB9);}
 }
 for(auto kind:{Kind::CpuRead,Kind::TransferRead,Kind::StorageDescriptorRead})
 for(auto alias:{Gen5CompleteUploadRange{255,2},{319,2},{0,512},r}){
  std::array<uint8_t,512> bytes;bytes.fill(0xB9);Gen5ConsumedStagingPlan p;
  assert(p.Initialize(bytes,512,spans,{},true));assert(p.RequireConsumer(alias,kind));
  assert(!p.DeclareUnused(r,Good())); // any one-byte alias is a real consumer
 }
 for(auto kind:{Kind::CpuRead,Kind::TransferRead,Kind::StorageDescriptorRead}){
  std::array<uint8_t,512> bytes;bytes.fill(0xB9);Gen5ConsumedStagingPlan p;
  assert(p.Initialize(bytes,512,spans,{},true));assert(p.DeclareUnused(r,Good()));
  assert(!p.RequireConsumer({255,2},kind));assert(p.State(r)==Gen5StagingSpanState::UnusedNoConsumers);
  assert(p.RequireConsumer({320,192},kind)); // exact half-open boundary
 }
 // Execute ACTUAL retile descriptor planner. Large alignment binds preceding
 // sampled bytes even though shader indices target the later color/table spans.
 for(size_t alignment:{4u,256u,512u,4096u}){
  Gen5ColorRetilePlan retile;constexpr size_t color=4864,linear=4096,table=8960;
  assert(MakeGen5ColorRetilePlan(27,32,32,4,65536,linear,color,table,
      alignment,UINT32_MAX,retile));
  const Gen5CompleteUploadRange sampled{4608,256};
  const std::array producers{sampled,Gen5CompleteUploadRange{color,linear},
      Gen5CompleteUploadRange{table,retile.staging_end-table}};
  const std::array<Gen5StagingConsumer,1> descriptors{{{{retile.descriptor_offset,
      retile.descriptor_bytes},Kind::StorageDescriptorRead}}};
  std::vector<uint8_t> bytes(retile.staging_end+4,0xB9);Gen5ConsumedStagingPlan p;
  assert(p.Initialize(bytes,retile.staging_end,producers,descriptors,true));
  const bool aliases=alignment>=512;
  assert(p.DeclareUnused(sampled,Good(256))==!aliases);
  if(aliases){std::memset(bytes.data()+sampled.offset,0,sampled.bytes);assert(p.CompleteCpu(sampled));}
  for(unsigned i=1;i<3;++i){auto v=producers[i];std::memset(bytes.data()+v.offset,0x53,v.bytes);
   assert(p.CompleteCpu(v));}
  assert(p.ReadyForTransfer());
  assert(p.CpuInitializationComplete(descriptors[0].range));
 }
}
''')

    def test_transactional_bounds_oom_and_actual_cache_full_fresh_read(self):
        self.execute(self.prefix('gen5_retained_image_cache.h') + r'''
#include <cstdlib>
bool fail_new=false;
void* operator new(size_t n){if(fail_new)throw std::bad_alloc();
 if(void* p=std::malloc(n?n:1))return p;throw std::bad_alloc();}
void operator delete(void* p) noexcept{std::free(p);}
void operator delete(void* p,size_t) noexcept{std::free(p);}
int main(){
 using Kind=Gen5StagingConsumerKind;
 std::array<uint8_t,32> bytes;bytes.fill(0xA7);const auto original=bytes;
 for(auto spans:std::vector<std::vector<Gen5CompleteUploadRange>>{
     {{0,0}},{{0,12},{8,4}},{{20,4},{0,4}},{{31,2}},{{33,1}},
     {{0,SIZE_MAX}},{{SIZE_MAX,1}},{{1,SIZE_MAX}}}){
  Gen5ConsumedStagingPlan p;assert(!p.Initialize(bytes,32,spans,{},true));
  assert(bytes==original);assert(!p.ReadyForTransfer());
 }
 const std::array<Gen5CompleteUploadRange,1> spans{{{8,8}}};
 for(auto c:std::array<Gen5StagingConsumer,4>{{{{31,2},Kind::CpuRead},
     {{SIZE_MAX,1},Kind::TransferRead},{{0,0},Kind::StorageDescriptorRead},
     {{0,1},static_cast<Kind>(99)}}}){
  Gen5ConsumedStagingPlan p;assert(!p.Initialize(bytes,32,spans,{&c,1},true));assert(bytes==original);
 }
 Gen5ConsumedStagingPlan bad_payload;assert(!bad_payload.Initialize(bytes,33,{}, {},true));
 std::vector<Gen5CompleteUploadRange> too_many(257,{0,1});
 Gen5ConsumedStagingPlan bounded;assert(!bounded.Initialize(bytes,32,too_many,{},true));
 std::vector<Gen5StagingConsumer> too_many_reads(1025,{{0,1},Kind::CpuRead});
 assert(!bounded.Initialize(bytes,32,{},too_many_reads,true));assert(bytes==original);
 Gen5ConsumedStagingPlan oom;fail_new=true;
 const bool allocated=oom.Initialize(bytes,32,spans,{},true);fail_new=false;
 assert(!allocated);assert(bytes==original);assert(!oom.ReadyForTransfer());
 assert(oom.Initialize(bytes,32,spans,{},true)); // refusal leaves retry/old fallback possible
 const auto after=bytes;
 assert(!oom.RequireConsumer({0,SIZE_MAX},Kind::CpuRead));assert(bytes==after);
 assert(!oom.RequireConsumer({0,1},static_cast<Kind>(99)));
 for(size_t i=0;i<Gen5ConsumedStagingPlan::MaxConsumers;++i)
  assert(oom.RequireConsumer({0,1},Kind::CpuRead));
 assert(!oom.RequireConsumer({0,1},Kind::CpuRead));
 std::memset(bytes.data()+8,0,8);assert(oom.CompleteCpu(spans[0]));assert(oom.ReadyForTransfer());
 // Actual cache contract: every attempt takes a fresh FULL source, including
 // tail/padding changes, before deriving the unused receipt. No content stamp.
 struct Image{unsigned handle{};};
 std::array<uint8_t,128> canonical;for(size_t i=0;i<canonical.size();++i)canonical[i]=uint8_t(i*17);
 unsigned reads=0,takes=0,destroyed=0;
 auto destroy=[&](Image& image){assert(image.handle);++destroyed;image={};};
 for(int change=-1;change<128;++change){
  Gen5RetainedImageCache<unsigned,Image> cache(8192,2);Image image{7},out;
  auto old=std::make_unique<uint8_t[]>(128);std::memcpy(old.get(),canonical.data(),128);
  assert(cache.Return(42,old,128,image,64,true,destroy));assert(!image.handle);
  auto current=canonical;if(change>=0)current[size_t(change)]^=1;
  std::array<uint8_t,128> fresh{};
  // The adapter must retain this same existing ordering and actual fresh read.
  ++reads;std::memcpy(fresh.data(),current.data(),fresh.size());
  assert(reads==takes+1);++takes;
  const bool hit=cache.Take(42,fresh,out,old,destroy);
  std::array<uint8_t,96> staging;staging.fill(0xD3);Gen5ConsumedStagingPlan p;
  const std::array<Gen5CompleteUploadRange,1> region{{{16,64}}};
  assert(p.Initialize(staging,92,region,{},true));auto proof=Good();proof.retained_hit=hit;
  assert(p.DeclareUnused(region[0],proof)==(change<0));
  if(change>=0){assert(!hit && !out.handle);assert(!p.ReadyForTransfer());
   std::fill_n(staging.data()+16,64,uint8_t(change));assert(p.CompleteCpu(region[0]));
   assert(p.RequireConsumer(region[0],Kind::TransferRead));
  }else{assert(hit&&out.handle==7);for(size_t i=16;i<80;++i)assert(staging[i]==0xD3);destroy(out);}
  assert(p.ReadyForTransfer());
  for(size_t i=0;i<staging.size();++i)if(i<16||i>=80)assert(staging[i]==0);
  assert(cache.EntryCount()==0);cache.Clear(destroy);
 }
 assert(reads==129&&takes==129&&destroyed==129);
}
''')


if __name__ == '__main__':
    unittest.main()
