"""CP DMA and retired shader GDS share one bounded, ordered session storage."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class GdsDma(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_fill_copy_retired_shader_visibility_bounds_and_failed_read(self):
        header = (ROOT / 'src/executor/ps5_desktop/gen5_gds_state.h').as_posix()
        self.execute('#include "' + header + '"\n' + r'''
#include <cassert>
#include <limits>
int main() {
 using Lsx4::Ps5Desktop::Gen5GdsState;
 Gen5GdsState s;
 std::array<std::byte,16> memory{};
 int reads=0,writes=0; bool allow_read=true,allow_write=true;
 auto read=[&](uint64_t a,void* p,size_t n){++reads;if(!allow_read||a!=0x10000||n>memory.size())return false;memcpy(p,memory.data(),n);return true;};
 auto write=[&](uint64_t a,const void* p,size_t n){++writes;if(!allow_write||a!=0x20000||n>memory.size())return false;memcpy(memory.data(),p,n);return true;};
 auto dma=[&](uint32_t src,uint32_t dst,uint64_t a,uint64_t b,uint32_t n){return s.TransferDma((src<<29)|(dst<<20),n,a,b,read,write);};
 assert(dma(2,1,0x12345678,4,4)&&s.words[1]==0x12345678);
 assert(reads==0&&writes==0);
 assert(dma(1,3,4,0x20000,4)&&writes==1);
 uint32_t v{};memcpy(&v,memory.data(),4);assert(v==0x12345678);
 v=71;memcpy(memory.data(),&v,4);
 assert(dma(0,1,0x10000,0,4)&&s.words[0]==71&&reads==1);
 // Shader retirement publishes into this same session before a CP read.
 auto retired=s.words;retired[0]+=9;
 assert(s.PublishRetired(std::as_bytes(std::span{retired}),true));
 assert(dma(1,0,0,0x20000,4));memcpy(&v,memory.data(),4);assert(v==80);
 // Byte copies and overlap use a source snapshot, not forward overwrite.
 assert(dma(1,1,0,1,7));
 auto raw=std::as_bytes(std::span{s.words});
 assert(raw[1]==std::byte{80}&&raw[5]==std::byte{0x78});
 const auto before=s.words;
 allow_read=false;assert(!dma(3,1,0x10000,0,4)&&s.words==before);
 allow_write=false;assert(!dma(1,3,0,0x20000,4)&&s.words==before);
 const int io=reads+writes;
 constexpr auto end=sizeof(s.words);
 assert(dma(2,1,0, end-4,4));
 assert(!dma(2,1,0,end,4));
 assert(!dma(1,3,end-3,0x20000,4));
 assert(!dma(1,3,UINT64_MAX,0x20000,4));
 assert(!dma(2,1,UINT64_C(0x100000000),0,4));
 assert(!dma(2,1,1,1,4));assert(!dma(2,1,1,0,3));
 assert(!dma(1,3,0,UINT64_MAX-1,4));
 assert(!dma(3,1,0,0,4));
 assert(!dma(1,2,0,0,4));
 assert(!dma(0,3,0x10000,0x20000,4)); // not this GDS contract
 assert(!dma(1,3,0,0x20000,0));
 assert(!dma(1,3,0,0x20000,end+4));
 assert(!s.TransferDma((1u<<29)|(3u<<20)|2u,4,0,0x20000,read,write));
 assert(!s.TransferDma((1u<<29)|(3u<<20),0x04000004,0,0x20000,read,write));
 assert(reads+writes==io);
 s={};assert(s.words[0]==0&&s.words.back()==0);
}
''')

    def test_presenter_lock_and_gpu_mapping_callbacks_not_deferred_or_cpu_bypass(self):
        source = (ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text(encoding='utf-8')
        body = execution.block(source, 'bool TransferVulkanGen5Gds(')
        self.assertLess(body.index('lock{g_mutex}'), body.index('g_presenter.gds.TransferDma'))
        self.assertIn('read_bytes(memory_context', body)
        self.assertIn('write_bytes(memory_context', body)
        runtime = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        body = execution.block(runtime, 'if (source_selection == 1u || destination_selection == 1u)')
        self.assertIn('length == 7u', body)
        self.assertIn('GpuGuestMemoryContext::Read', body)
        self.assertIn('GpuGuestMemoryContext::Write', body)
        self.assertNotIn('deferred_dma_writes', body)
        self.assertNotIn('TryWriteGuestBytes', body)

    def test_actual_astro_raw_wait_packets_complete_before_return(self):
        header = (ROOT / 'src/executor/ps5_desktop/gen5_gds_state.h').as_posix()
        self.execute('#include "' + header + '"\n' + r'''
#include <cassert>
int main(){
 Lsx4::Ps5Desktop::Gen5GdsState s;
 int reads=0,writes=0;uint32_t output=99;bool writable=true;
 auto read=[&](uint64_t,void*,size_t){++reads;return false;};
 auto write=[&](uint64_t a,const void* p,size_t n){
  ++writes;if(!writable||a!=0x56f6e6000ULL||n!=4)return false;
  memcpy(&output,p,n);return true;
 };
 // Exact packet words captured on Vivo; RAW_WAIT is bit30 of ordinal7.
 s.words[1]=123;
 assert(s.TransferDma(0xc6106000,0x40000004,0,4,read,write));
 assert(s.words[1]==0&&reads==0&&writes==0);
 assert(s.TransferDma(0xa4306000,0x40000004,4,0x56f6e6000ULL,read,write));
 assert(output==0&&writes==1); // publication completed, not a deferred success
 auto retired=s.words;retired[1]=71;
 assert(s.PublishRetired(std::as_bytes(std::span{retired}),true));
 assert(s.TransferDma(0xa4306000,0x40000004,4,0x56f6e6000ULL,read,write));
 assert(output==71&&writes==2);
 writable=false;assert(!s.TransferDma(0xa4306000,0x40000004,4,0x56f6e6000ULL,read,write));
 assert(output==71&&s.words[1]==71);
 const auto before=s.words;const auto calls=reads+writes;
 for(unsigned bit:std::array{26u,27u,28u,29u,31u}){
  assert(!s.TransferDma(0xc6106000,0x40000004|(1u<<bit),0,4,read,write));
  assert(s.words==before&&reads+writes==calls);
 }
 assert(!s.TransferDma(0xc6106000,0x40000004,0,sizeof(s.words),read,write));
 assert(s.words==before&&reads+writes==calls);
}
''')


if __name__ == '__main__':
    unittest.main()
