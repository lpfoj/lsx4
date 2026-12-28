"""Run actual C++ snapshot lifetime, freshness and bounded-reuse contracts."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]

class AttachmentSnapshot(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_fresh_reads_exclusive_leases_failure_padding_and_bounds(self):
        header=(ROOT/'src/executor/ps5_desktop/gen5_attachment_snapshot.h').as_posix()
        self.execute('#include "'+header+'"\n#include <cassert>\n#include <cstring>\n'+r'''
using namespace Lsx4::Ps5Desktop;
int main(){
 Gen5AttachmentSnapshotPool pool(8192,2);
 uint8_t* first{};
 {
  Gen5AttachmentSnapshot a,b;
  assert(a.empty());
  assert(a.Read(&pool,4096,[](void* p,size_t n){memset(p,0x79,n);return true;}));
  first=a.data();
  assert(b.Read(&pool,2048,[](void* p,size_t n){memset(p,0x17,n);return true;}));
  assert(a.data()!=b.data());assert(a.data()[4095]==0x79);
  std::span<const uint8_t> input=a;std::span<uint8_t> output=a;
  output[0]=9;assert(input[0]==9 && input.back()==0x79);
 }
 assert(pool.RetainedBytes()==6144);
 {
  Gen5AttachmentSnapshot a;
  unsigned reads=0;
  assert(a.Read(&pool,4096,[&](void* p,size_t n){++reads;memset(p,0x34,n);return true;}));
  assert(a.data()==first && a.data()[4095]==0x34 && reads==1 && pool.hits==1);
  assert(!a.Read(&pool,4096,[](void* p,size_t){memset(p,8,17);return false;}));
  assert(a.empty() && a.data()==nullptr);
  try{a.Read(&pool,4096,[](void*,size_t)->bool{throw 7;});assert(false);}catch(int e){assert(e==7);}
  assert(a.empty());
 }
 assert(pool.RetainedBytes()<=8192);
 {
  Gen5AttachmentSnapshot big;
  assert(big.Read(&pool,8193,[](void* p,size_t n){memset(p,5,n);return true;}));
  assert(pool.RetainedBytes()==0 && big.size()==8193);
 }
 assert(pool.RetainedBytes()==0);
 {
  Gen5AttachmentSnapshot off;
  assert(off.Read(nullptr,99,[](void* p,size_t n){auto* b=static_cast<uint8_t*>(p);
   for(size_t i=0;i<n;++i)assert(!b[i]);memset(p,0x89,n);return true;}));
  assert(off.size()==99 && off.data()[98]==0x89);
 }
}
''')

    def test_renderer_read_publication_scope(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        self.assertIn('draw.native_raster_domain && presenter.attachment_snapshot_pool_diagnostic',source)
        self.assertIn('snapshot.Read(attachment_pool,bytes',source)
        self.assertIn('snapshot.Read(attachment_pool,image.guest_size',source)
        self.assertIn('std::span<std::uint8_t> tiled=native_colors',source)
        self.assertIn('retile_color(slot,static_cast<std::span<std::uint8_t>>(snapshot),color.tile)',source)
        self.assertIn('write_bytes(memory_context,color.address,publication,snapshot.size())',source)

if __name__=='__main__':unittest.main()
