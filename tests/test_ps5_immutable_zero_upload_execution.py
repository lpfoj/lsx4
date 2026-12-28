"""Execute immutable defined-zero ownership; no renderer/device/build actions."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT=Path(__file__).resolve().parents[1]
HEADER=ROOT/'src/executor/ps5_desktop/gen5_immutable_zero_upload.h'
PREAMBLE='#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+HEADER.as_posix()+'"\n'+r'''
#include <algorithm>
#include <cassert>
#include <cstdlib>
#include <limits>
#include <thread>
#include <type_traits>
using namespace Lsx4::Ps5Desktop;
bool fail_new{},no_alloc{};unsigned allocations{},frees{};size_t last_allocation{};
void*operator new(size_t bytes){assert(!no_alloc);if(fail_new){fail_new=false;throw std::bad_alloc();}
 if(auto*p=std::malloc(bytes?bytes:1)){++allocations;last_allocation=bytes;return p;}throw std::bad_alloc();}
void operator delete(void*p)noexcept{if(p)++frees;std::free(p);}
void operator delete(void*p,size_t)noexcept{if(p)++frees;std::free(p);}
'''


class ImmutableZeroUpload(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute

    def test_default_off_invalid_and_oom_are_transactional_old_fallback(self):
        self.execute(PREAMBLE+r'''
int main(){
 no_alloc=true;Gen5ImmutableZeroUpload zeros;
 assert(!zeros.TryGet(0)&&!zeros.TryGet(Gen5ImmutableZeroUpload::MaxBytes+1)&&!zeros.TryGet(SIZE_MAX));
 assert(!allocations&&!frees);no_alloc=false;fail_new=true;
 assert(!zeros.TryGet(4096)&&!fail_new&&!allocations&&!frees);
 auto pin=zeros.TryGet(1);assert(pin&&allocations==1&&!frees);
 assert(last_allocation>=Gen5ImmutableZeroUpload::MaxBytes&&last_allocation<Gen5ImmutableZeroUpload::MaxBytes+1024);
 fail_new=true;no_alloc=true;
 assert(!zeros.TryGet(0)&&!zeros.TryGet(SIZE_MAX));
 auto again=zeros.TryGet(4096);assert(again&&again.get()==pin.get()&&fail_new&&allocations==1&&!frees);
 no_alloc=false;fail_new=false;
}
''')

    def test_entire_payload_all_zero_same_owner_overlapping_pins_warm_noalloc(self):
        self.execute(PREAMBLE+r'''
static_assert(Gen5ImmutableZeroUpload::MaxBytes==32u*1024u*1024u);
static_assert(std::is_same_v<Gen5ImmutableZeroUpload::Pin,std::shared_ptr<const Gen5ImmutableZeroUpload::Owner>>);
static_assert(std::is_same_v<decltype(std::declval<const Gen5ImmutableZeroUpload::Owner&>().Bytes()),std::span<const uint8_t>>);
static_assert(!std::is_copy_constructible_v<Gen5ImmutableZeroUpload>&&!std::is_move_constructible_v<Gen5ImmutableZeroUpload>);
static_assert(!std::is_default_constructible_v<Gen5ImmutableZeroUpload::Owner>);
int main(){
 Gen5ImmutableZeroUpload zeros;auto first=zeros.TryGet(4096);assert(first);
 auto bytes=first->Bytes();assert(bytes.size()==Gen5ImmutableZeroUpload::MaxBytes);
 assert(std::all_of(bytes.begin(),bytes.end(),[](auto b){return b==0;}));
 const auto*pointer=bytes.data();const auto before=allocations,free_before=frees;
 no_alloc=true;fail_new=true;
 std::array<Gen5ImmutableZeroUpload::Pin,64>pins;
 for(unsigned i=0;i<pins.size();++i){size_t requested=i==63?Gen5ImmutableZeroUpload::MaxBytes:size_t(i+1)*4096;
  pins[i]=zeros.TryGet(requested);assert(pins[i]&&pins[i].get()==first.get());
  auto span=pins[i]->Bytes().first(requested);assert(span.data()==pointer&&span.front()==0&&span.back()==0);}
 for(unsigned i=0;i<128;++i){auto pin=zeros.TryGet(1u+(i*65537u)%Gen5ImmutableZeroUpload::MaxBytes);
  assert(pin.get()==first.get()&&pin->Bytes().data()==pointer);}
 assert(allocations==before&&frees==free_before&&fail_new);
 for(auto&pin:pins)pin.reset();first.reset();assert(frees==free_before); // helper still owns the ONE backing
 auto final=zeros.TryGet(32u*1024u*1024u);assert(final->Bytes().data()==pointer&&allocations==before);
 no_alloc=false;fail_new=false;
}
''')

    def test_pins_keep_defined_bytes_after_helper_destruction_and_cross_thread_release(self):
        self.execute(PREAMBLE+r'''
int main(){
 Gen5ImmutableZeroUpload::Pin first,second;const uint8_t*pointer{};
 {Gen5ImmutableZeroUpload zeros;first=zeros.TryGet(7);second=zeros.TryGet(Gen5ImmutableZeroUpload::MaxBytes);
  assert(first.get()==second.get());pointer=first->Bytes().data();}
 assert(allocations==1&&!frees&&first->Bytes().data()==pointer);
 assert(std::all_of(second->Bytes().begin(),second->Bytes().end(),[](auto b){return b==0;}));
 first.reset();assert(!frees&&second->Bytes()[Gen5ImmutableZeroUpload::MaxBytes-1]==0);
 std::thread release([pin=std::move(second)]()mutable{assert(pin->Bytes().front()==0&&pin->Bytes().back()==0);pin.reset();});
 release.join();assert(!second&&frees==allocations);
}
''')

    def test_ps4_header_contributes_no_tokens(self):
        compiler,env,msvc=support.compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-zero-upload-ps4-') as directory:
            cpp=Path(directory)/'test.cpp';cpp.write_text('#include "'+HEADER.as_posix()+'"\nint preserved;')
            result=subprocess.run(compiler+(['/EP',str(cpp)] if msvc else ['-E','-P',str(cpp)]),cwd=directory,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            text=re.sub(r'^\s*#pragma once\s*$','',result.stdout,flags=re.M)
            self.assertEqual(re.findall(r'\w+|[^\s]',text),['int','preserved',';'])

    def test_external_caller_cannot_construct_a_second_owner_with_empty_braces(self):
        compiler,env,msvc=support.compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-zero-upload-private-') as directory:
            cpp=Path(directory)/'test.cpp'
            cpp.write_text('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+HEADER.as_posix()+
                           '"\nvoid forbidden(){Lsx4::Ps5Desktop::Gen5ImmutableZeroUpload::Owner forged({});}\n')
            result=subprocess.run(compiler+(['/c',str(cpp)] if msvc else ['-c',str(cpp)]),cwd=directory,env=env,capture_output=True,text=True)
            self.assertNotEqual(result.returncode,0,'A caller bypassed the helper and created an extra32MiB owner')


if __name__=='__main__':
    unittest.main()
