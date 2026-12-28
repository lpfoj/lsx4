"""Execute PS5 media's guest-address callback transport, not native x64 calls."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
HEADER = (ROOT / 'src/executor/ps5_desktop/avplayer_guest_io.h').as_posix()
HARNESS = r'''
#include <cassert>
#include <cstring>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>
using namespace Lsx4::Ps5Desktop::AvPlayer;
struct Machine {
 static constexpr uint64_t Base=0x10000000;
 GuestAccess access;
 MemoryCallbacks memory{71,1,2,3,4};
 FileCallbacks file{72,5,6,7,8};
 std::map<uint64_t,std::vector<uint8_t>> allocations;
 std::vector<uint8_t> data=std::vector<uint8_t>(150003);
 uint64_t next=Base, fail_call=0, invalid_allocation=0;
 unsigned opened=0,closed=0,freed=0,read_calls=0,alloc_calls=0,fail_allocate_number=0;
 bool deny_read=false,deny_write=false,deny_writable=false,throw_call=false,overread=false,short_read=false;
 std::string path;
 GuestFile* reenter=nullptr;
 uint8_t* Bytes(uint64_t address,size_t bytes) {
  auto it=allocations.upper_bound(address);
  if(it==allocations.begin())return nullptr;
  --it; auto offset=address-it->first;
  return offset<=it->second.size() && bytes<=it->second.size()-offset ? it->second.data()+offset : nullptr;
 }
 Machine() {
  for(size_t i=0;i<data.size();++i)data[i]=uint8_t(i*31+7);
  access.read=[&](uint64_t p,void* dst,size_t n){auto src=Bytes(p,n);if(!src||deny_read)return false;std::memcpy(dst,src,n);return true;};
  access.write=[&](uint64_t p,const void* src,size_t n){auto dst=Bytes(p,n);if(!dst||deny_write)return false;std::memcpy(dst,src,n);return true;};
  access.writable=[&](uint64_t p,size_t n){return !deny_writable&&Bytes(p,n)!=nullptr;};
  access.call=[&](uint64_t fn,std::span<const uint64_t> args,uint64_t& out){
   if(throw_call)throw std::runtime_error("guest callback failed");
   if(fn==fail_call)return false;
   if(fn==1||fn==3) {
    assert(args.size()==3&&args[0]==71);++alloc_calls;
    if(alloc_calls==fail_allocate_number){out=0;return true;}
    if(invalid_allocation){out=invalid_allocation;return true;}
    next=(next+args[1]-1)&~(args[1]-1);out=next;
    allocations.emplace(next,std::vector<uint8_t>(args[2],0xC7));next+=args[2]+256;return true;
   }
   if(fn==2||fn==4){assert(args.size()==2&&args[0]==71);assert(allocations.erase(args[1])==1);++freed;out=0;return true;}
   assert(args[0]==72);
   if(fn==5){assert(args.size()==2);auto ptr=Bytes(args[1],1);assert(ptr);path=reinterpret_cast<char*>(ptr);++opened;out=0;return true;}
   if(fn==6){assert(args.size()==1);++closed;out=0;return true;}
   if(fn==8){assert(args.size()==1);out=data.size();return true;}
   if(fn==7){
    assert(args.size()==4&&args[3]<=GuestFile::ChunkBytes);++read_calls;
    if(reenter){std::array<uint8_t,4> b{};assert(reenter->Read(b)==GuestFile::ReadError);
     assert(reenter->Seek(0,0)==-1);assert(!reenter->Close());assert(!reenter->Open("nested.mp4"));}
    auto ptr=Bytes(args[1],args[3]);assert(ptr);assert(args[2]<=data.size()&&args[3]<=data.size()-args[2]);
    out=short_read?std::min<uint64_t>(7,args[3]):args[3];std::memcpy(ptr,data.data()+args[2],out);
    if(overread)out=args[3]+1;return true;
   }
   assert(false);return false;
  };
 }
};
'''


class AvPlayerGuestIo(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def run_cpp(self, test):
        self.execute('#include "' + HEADER + '"\n' + HARNESS + '\nint main(){\n' + test + '\n}\n')

    def test_real_eof_seek_chunks_guest_pointers_and_reentry(self):
        self.run_cpp(r'''
 Machine m;
 {
  GuestFile f(m.access,m.memory,m.file);m.reenter=&f;
  assert(f.Open("/app0/data/prein/video/clip.mp4"));
  assert(m.path=="/app0/data/prein/video/clip.mp4"&&f.Size()==m.data.size());
  assert(m.allocations.size()==2);assert(!f.Open("again"));
  std::vector<uint8_t> result(m.data.size()+17,0xE7);
  size_t total=0;
  while(total<m.data.size()){
   auto count=f.Read(std::span<uint8_t>(result).subspan(total));assert(count>0&&count<=65536);total+=count;
  }
  assert(total==m.data.size()&&m.read_calls==3);
  assert(std::equal(m.data.begin(),m.data.end(),result.begin()));
  for(size_t i=m.data.size();i<result.size();++i)assert(result[i]==0xE7);
  assert(f.Read(result)==0);assert(m.read_calls==3); // no invented successful data at EOF
  assert(f.Seek(-3,2)==int64_t(m.data.size()-3));
  std::array<uint8_t,9> tail{};assert(f.Read(tail)==3);
  assert(std::equal(tail.begin(),tail.begin()+3,m.data.end()-3));
  assert(f.Seek(0,0)==0);assert(f.Seek(17,1)==17);assert(f.Seek(-2,1)==15);
  assert(f.Seek(INT64_MIN,1)==-1&&f.Position()==15);
  assert(f.Seek(INT64_MAX,1)==-1&&f.Position()==15);
  assert(f.Seek(0,3)==-1&&f.Position()==15);
  m.short_read=true;assert(f.Read(tail)==7&&f.Position()==22);
  assert(f.Close());assert(m.closed==1&&m.freed==2&&m.allocations.empty());
  assert(f.Close());assert(m.closed==1);assert(f.Read(tail)==-1);
 }
 assert(m.closed==1&&m.freed==2);
''')

    def test_open_failures_and_decoder_callback_errors(self):
        self.run_cpp(r'''
 for(unsigned failure=0;failure<7;++failure){
  Machine m;
  if(failure==0)m.fail_allocate_number=1;
  if(failure==1)m.deny_write=true;
  if(failure==2)m.fail_call=5;
  if(failure==3)m.fail_call=8;
  if(failure==4)m.fail_allocate_number=2;
  if(failure==5)m.throw_call=true;
  if(failure==6)m.invalid_allocation=UINT64_MAX;
  {GuestFile f(m.access,m.memory,m.file);assert(!f.Open("clip.mp4"));assert(f.Size()==0);}
  assert(m.closed==m.opened);assert(m.allocations.empty());
 }
 {Machine m;GuestFile f(m.access,m.memory,m.file);
  assert(!f.Open(""));assert(!f.Open(std::string(4096,'a')));
  assert(!f.Open(std::string_view("x\0y",3)));assert(m.alloc_calls==0);}
 for(unsigned failure=0;failure<5;++failure){
  Machine m;GuestFile f(m.access,m.memory,m.file);assert(f.Open("clip.mp4"));
  if(failure==0)m.deny_writable=true;
  if(failure==1)m.fail_call=7;
  if(failure==2)m.overread=true;
  if(failure==3)m.deny_read=true;
  if(failure==4)m.throw_call=true;
  std::array<uint8_t,19> dst;dst.fill(0xE7);auto before=dst;
  assert(f.Read(dst)==GuestFile::ReadError);assert(dst==before&&f.Position()==0);
  m.throw_call=false;assert(f.Close());assert(m.allocations.empty());
 }
''')

    def test_buffer_exact_spans_texture_allocator_and_duplicate_release(self):
        self.run_cpp(r'''
 Machine m;
 {GuestBuffer b(m.access,m.memory);assert(!b.Allocate(0));assert(!b.Allocate(16,false,3));
  assert(b.Allocate(19,true,256));assert(b.Address()>=Machine::Base&&b.Size()==19);
  assert(!b.Allocate(19));std::array<uint8_t,19> source{},out{};source.fill(17);
  assert(b.Write(source.data(),source.size()));assert(b.Read(out.data(),out.size()));assert(out==source);
  assert(!b.Read(out.data(),20));assert(!b.Write(source.data(),2,18));assert(!b.Read(out.data(),1,SIZE_MAX));
  assert(b.Read(out.data(),0,19));assert(!b.Writable(20));
  b.Reset();b.Reset();assert(m.freed==1&&m.allocations.empty());assert(!b.Read(out.data(),0));}
 assert(m.freed==1);
''')


if __name__ == '__main__':
    unittest.main()
