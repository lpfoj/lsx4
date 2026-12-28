"""Execute exact SDK banks, guest ABI publication and version-cache isolation."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
HEADER = (ROOT / 'src/executor/ps5_desktop/agc_versioned_defaults.h').as_posix()


class VersionedAgcDefaults(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_every_supported_version_and_bank_matches_pinned_source(self):
        self.execute('#include "' + HEADER + '"\n' + r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop::VersionedAgcDefaults;
uint32_t word(const std::vector<uint8_t>& v,size_t at){uint32_t x;memcpy(&x,v.data()+at,4);return x;}
uint64_t ptr(const std::vector<uint8_t>& v,size_t at){uint64_t x;memcpy(&x,v.data()+at,8);return x;}
int main(){
 const uint64_t base=0x700000000ULL;
 for(uint32_t version=0;version<14;++version) for(bool internal:{false,true}) {
  const auto* s=Select(version,internal);assert(s);
  Layout l;assert(Plan(*s,l));std::vector<uint8_t> blob{99};assert(Build(*s,base,blob));
  assert(blob.size()==l.bytes&&word(blob,0x38)==s->count&&word(blob,0x3c)==0);
  assert(ptr(blob,0x30)==base+l.types);
  assert(memcmp(blob.data()+l.types,s->types,size_t(s->count)*12)==0);
  for(size_t b=0;b<4;++b){
   const auto& bank=s->banks[b];assert(word(blob,0x20+b*4)==bank.registerCount);
   assert(ptr(blob,b*8)==(bank.pointerCount?base+l.tables[b]:0));
   if(bank.registerCount)assert(memcmp(blob.data()+l.registers[b],bank.registers,size_t(bank.registerCount)*8)==0);
   for(uint32_t p=0;p<bank.pointerCount;++p){
    const auto addr=ptr(blob,l.tables[b]+p*8);assert(addr==base+l.registers[b]+bank.offsets[p]*8);
    assert(word(blob,addr-base)==bank.registers[bank.offsets[p]].offset);
    assert(word(blob,addr-base+4)==bank.registers[bank.offsets[p]].value);
   }
  }
 }
 // Independently checked V7 ABI: 703 physical records, not 205 simplified ones.
 const auto* v7=Select(7,false);assert(v7->count==127);
 assert(v7->banks[0].registerCount==489&&v7->banks[0].pointerCount==78);
 assert(v7->banks[1].registerCount==159&&v7->banks[1].pointerCount==29);
 assert(v7->banks[2].registerCount==55&&v7->banks[2].pointerCount==20);
 assert(v7->types[0]==0xe24f806d&&v7->types[1]==0x00040400&&v7->types[2]==0);
 assert(v7->banks[0].registers[0].offset==0x202&&v7->banks[0].registers[0].value==0xcc0010);
 assert(Select(13,false)==Select(11,false));assert(Select(12,true)==Select(10,true));
 assert(Select(0,true)->banks[3].registerCount==4); // fourth bank cannot disappear
 assert(!Select(14,false)&&!Select(UINT32_MAX,true));
}
''')

    def test_invalid_contract_address_or_offsets_never_partially_publish(self):
        self.execute('#include "' + HEADER + '"\n' + r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop::VersionedAgcDefaults;
int main(){
 auto bad=*Select(7,false);Layout layout{};layout.bytes=71;
 std::vector<uint8_t> output{1,2,3};const auto before=output;
 assert(!Build(bad,0,output)&&output==before);
 assert(!Build(bad,0x700000001ULL,output)&&output==before);
 assert(!Build(bad,UINT64_MAX-7,output)&&output==before);
 uint16_t invalid=489;bad.banks[0].offsets=&invalid;bad.banks[0].pointerCount=1;
 assert(!Plan(bad,layout)&&layout.bytes==71);assert(!Build(bad,0x700000000ULL,output)&&output==before);
 bad=*Select(7,false);bad.banks[2].registers=nullptr;assert(!Build(bad,0x700000000ULL,output)&&output==before);
 bad=*Select(7,false);bad.types=nullptr;assert(!Build(bad,0x700000000ULL,output)&&output==before);
 bad=*Select(7,false);bad.banks[0].registerCount=65537;assert(!Plan(bad,layout));
}
''')

    def test_real_hle_cache_publishes_only_complete_guest_write_and_separates_versions(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        function = execution.block(source, 'bool TryGetVersionedAgcRegisterDefaults(')
        self.execute('#include "' + HEADER + '"\n' + r'''
#include <cassert>
#include <mutex>
#include <map>
#include <thread>
#include <atomic>
constexpr uint64_t LSX4_PS5_GUEST_PAGE_SIZE=16384;
struct Runtime{std::mutex mutex;std::array<std::array<uint64_t,14>,2> agc_versioned_register_defaults{};}g_runtime;
std::mutex memory_mutex;std::map<uint64_t,std::vector<uint8_t>> memory;
uint64_t cursor=0x700000000ULL;bool fail_alloc=false,fail_write=false;unsigned frees=0;
bool TryAllocateLibcHeap(size_t n,uint64_t,uint64_t& out){
 std::lock_guard l(memory_mutex);if(fail_alloc)return false;
 out=cursor;cursor+=(n+16383)&~uint64_t{16383};memory[out]=std::vector<uint8_t>(n);return true;
}
bool TryWriteGuestBytes(uint64_t a,const void* p,size_t n){
 std::lock_guard l(memory_mutex);if(fail_write)return false;auto& v=memory.at(a);assert(v.size()==n);memcpy(v.data(),p,n);return true;
}
void FreeLibcHeap(uint64_t a){std::lock_guard l(memory_mutex);assert(memory.erase(a)==1);++frees;}
''' + function + r'''
int main(){
 uint64_t out=99;
 fail_alloc=true;assert(TryGetVersionedAgcRegisterDefaults(7,false,out)&&out==0&&memory.empty());
 fail_alloc=false;fail_write=true;assert(TryGetVersionedAgcRegisterDefaults(7,false,out)&&out==0&&memory.empty()&&frees==1);
 assert(g_runtime.agc_versioned_register_defaults[0][7]==0);
 fail_write=false;assert(TryGetVersionedAgcRegisterDefaults(7,false,out)&&out);const auto a=out;
 assert(TryGetVersionedAgcRegisterDefaults(7,false,out)&&out==a&&memory.size()==1);
 assert(TryGetVersionedAgcRegisterDefaults(8,false,out)&&out!=a);const auto b=out;
 assert(TryGetVersionedAgcRegisterDefaults(7,true,out)&&out!=a&&out!=b&&memory.size()==3);
 assert(TryGetVersionedAgcRegisterDefaults(UINT32_MAX,false,out)&&out==0&&memory.size()==3);
 std::array<uint64_t,8> results{};std::vector<std::thread> threads;
 for(size_t i=0;i<8;++i)threads.emplace_back([&,i]{assert(TryGetVersionedAgcRegisterDefaults(11,false,results[i]));});
 for(auto& t:threads)t.join();for(auto r:results)assert(r==results[0]&&r);
 assert(memory.size()==4);assert(g_runtime.agc_versioned_register_defaults[0][11]==results[0]);
}
''')

    def test_opt_in_isolation_and_session_reset(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        route = execution.block(source, 'if (symbol == "2JtWUUiYBXs" ||')
        self.assertLess(route.index('if (UseFullGen5Graphics())'), route.index('if (version != 7'))
        self.assertIn('return TryGetAgcRegisterDefaults(', route)
        legacy = execution.block(source, 'bool TryGetAgcRegisterDefaults(')
        self.assertNotIn('Versioned', legacy)
        self.assertIn('AgcPrimaryRegisterDefaults, 127u', legacy)
        self.assertIn('g_runtime.agc_versioned_register_defaults = {};', source)
        new = execution.block(source, 'bool TryGetVersionedAgcRegisterDefaults(')
        self.assertLess(new.index('TryWriteGuestBytes'), new.index('cached = allocation'))
        self.assertIn('if (!published) FreeLibcHeap(allocation)', new)


if __name__ == '__main__':
    unittest.main()
