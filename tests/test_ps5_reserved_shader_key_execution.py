from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as extract

ROOT=Path(__file__).resolve().parents[1]

class ReservedShaderKey(unittest.TestCase):
    execute=extract.ExactSnapshotRetry.execute

    def test_actual_key_words_and_hash_identical_with_one_allocation(self):
        header=ROOT/'src/executor/ps5_desktop/gen5_shader_reuse_key.h'
        body=extract.block(header.read_text(),'inline std::vector<std::uint64_t> Gen5ShaderReuseKey(')
        body=body.replace('Gen5ShaderReuseKey(','ReservedKey(',1)
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+header.as_posix()+'"\n'+r'''
#include <cassert>
#include <cstdlib>
size_t allocations{};
void* operator new(size_t n){++allocations;if(auto*p=std::malloc(n?n:1))return p;throw std::bad_alloc();}
void operator delete(void*p)noexcept{std::free(p);}void operator delete(void*p,size_t)noexcept{std::free(p);}
#define LSX4_PS5_RESERVED_SHADER_KEY 1
namespace Lsx4::Ps5Desktop {
'''+body+r'''
}
using namespace Lsx4::Ps5Desktop;
int main(){
 Gen5ComputeCompileRequest r;std::shared_ptr<const std::vector<uint32_t>> pin;
 for(unsigned n:{0u,1u,5u,16u,32u,33u}){
  r.vertex_fetch.attributes.resize(n);r.immutable_spirv_output=&pin;r.optimize_spirv=true;
  r.shader_address=0xabcdef;r.shader_trap_enabled=n%2==0;
  for(unsigned i=0;i<n;++i){auto&a=r.vertex_fetch.attributes[i];a.descriptor={i,2u*i,3u*i,4u*i};a.semantic=i;a.fetch_index=i;}
  for(unsigned i=0;i<r.pixel_interpolator_settings.size();++i)r.pixel_interpolator_settings[i]=i+n;
  allocations=0;auto original=Gen5ShaderReuseKey(r);auto old_allocations=allocations;
  allocations=0;auto reserved=ReservedKey(r);auto new_allocations=allocations;
  assert(original==reserved&&Gen5SparseShaderLookupHash(original,r.code)==Gen5SparseShaderLookupHash(reserved,r.code));
  if(n<=32){assert(new_allocations==1&&old_allocations>1);}else assert(new_allocations==old_allocations);
  r.immutable_spirv_output=nullptr;allocations=0;auto ordinary=ReservedKey(r);
  assert(ordinary==original&&allocations==old_allocations);
 }
}
''')

if __name__=='__main__':unittest.main()
