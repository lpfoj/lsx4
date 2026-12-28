"""Real plan/publication and extracted production receipt, explicit I/O seam.

Not a phone/GPU acceptance test. Compare every output byte against full fresh
publication, including padding changed after the initial renderer snapshot.
"""
import unittest
from tests import test_ps5_queued_output_execution as queued
from tests import test_exact_snapshot_retry_execution as extract


class PreservedCanonicalRead(unittest.TestCase):
    execute=queued.QueuedOutput.execute

    def fixture(self):
        receipt=extract.block((queued.BASE/'gen5_protected_canonical_io.h').read_text(),'bool ReadPreserved(')
        return '#define LSX4_PS5_DESKTOP_PATH 1\n'+queued.include('gen5_gpu_output_publication.h')+r'''
#include <cassert>
#include <cstdio>
using namespace Lsx4::Ps5Desktop;
using Gate=Gen5GpuOutputAuthority;
struct Io {
 uint64_t base=0x100000;std::vector<uint8_t> memory;
 size_t reads{},read_bytes{},writes{};bool fail_read{},fail_write{};
 bool Transfer(uint64_t address,void* data,size_t bytes,bool write) {
  assert(data&&bytes&&address>=base&&address-base<=memory.size()&&bytes<=memory.size()-(address-base));
  if(write){++writes;if(fail_write)return false;std::memcpy(memory.data()+address-base,data,bytes);}
  else{++reads;read_bytes+=bytes;if(fail_read)return false;std::memcpy(data,memory.data()+address-base,bytes);}
  return true;
 }
};
struct Receipt {
 std::shared_ptr<Io> owner_;Gate::Range range_;
 bool Read(std::span<uint8_t> data)const noexcept{return data.size()==range_.bytes&&owner_->Transfer(range_.address,data.data(),data.size(),false);}
 bool Write(std::span<const uint8_t> data)const noexcept{return data.size()==range_.bytes&&owner_->Transfer(range_.address,const_cast<uint8_t*>(data.data()),data.size(),true);}
'''+receipt+r'''
};
struct Protect {
 unsigned rights=3,restores{};
 static bool Set(void*c,uint64_t,size_t,uint32_t rights)noexcept{auto&p=*static_cast<Protect*>(c);p.rights=rights;if(rights)++p.restores;return true;}
 static bool Notify(void*)noexcept{return true;}
 static bool Wait(void*,const std::atomic<Gate::Phase>*,Gate::Phase)noexcept{return false;}
 static void Wake(void*,const std::atomic<Gate::Phase>*)noexcept{}
};
size_t storage(unsigned w,unsigned h,unsigned element){
 const unsigned bits=std::countr_zero(65536u/element);
 const auto bx=1u<<((bits+1u)/2u),by=1u<<(bits/2u);
 return size_t((w+bx-1)/bx)*((h+by-1)/by)*65536u;
}
'''

    def test_native_and_linear_all_bytes_match_fresh_full_read_with_far_less_io(self):
        self.execute(self.fixture()+r'''
int main(){for(auto a:{std::array<unsigned,4>{27,1920,1080,4},{24,1920,1080,4},
 {24,1920,1080,1},{27,2048,1024,4},{27,17,16,4},{27,257,4096,4},{0,8192,6,4}}){
 const auto [mode,w,h,element]=a;
 const auto bytes=mode?storage(w,h,element):size_t(w)*h*element;
 auto plan=Gen5CanonicalImageUpdate::Create({mode,w,h,element,bytes,size_t(w)*h*element});assert(plan);
 auto pub=Gen5GpuOutputPublication::Create(plan);assert(pub);
 auto io=std::make_shared<Io>();io->memory.resize(bytes);
 for(size_t i=0;i<bytes;++i)io->memory[i]=uint8_t(i*13u+(i>>16));
 // These are FRESH canonical bytes at real publication time, not cached old padding.
 auto expected=io->memory;std::vector<uint8_t> linear(size_t(w)*h*element);
 for(size_t i=0;i<linear.size();++i)linear[i]=uint8_t(i*31u+0x79);
 plan->ApplyAdmitted(linear,expected);
 Receipt receipt{io,{io->base,bytes,0,71}};Protect p;Gate gate;
 std::array<Gate::View,1> views{{{io->base,bytes,0,71,3,false}}};
 assert(gate.Arm(receipt.range_,views,4096,{&p,Protect::Set,Protect::Notify,Protect::Wait,Protect::Wake})==Gate::ArmResult::Ready);
 assert(gate.Commit()&&!p.rights);
 assert(pub->MaterializeRetired(gate,linear,[&](const auto& plan,auto dst){return receipt.ReadPreserved(plan,dst);},
  [&](auto src){return receipt.Write(src);}));
 assert(io->memory==expected&&io->writes==1&&p.rights==3);
 assert(io->read_bytes<=bytes&&io->reads<=16);
 if(w==1920&&element==4){assert(io->read_bytes<bytes/4);}
 if(w==2048||mode==0){assert(!io->read_bytes&&!io->reads);}
 if(w==257){assert(!plan->HasPreservedMap()&&io->read_bytes==bytes&&io->reads==1);}
 std::printf("mode=%u %ux%u elem=%u old=%zu read=%zu calls=%zu\n",mode,w,h,element,bytes,io->read_bytes,io->reads);
}}
''')

    def test_failed_partial_read_or_write_never_releases_unpublished_bytes(self):
        self.execute(self.fixture()+r'''
int main(){for(bool write_failure:{false,true}){
 const auto bytes=storage(1920,1080,4);auto plan=Gen5CanonicalImageUpdate::Create({27,1920,1080,4,bytes,1920u*1080u*4u});
 assert(plan&&plan->HasPreservedMap());auto pub=Gen5GpuOutputPublication::Create(plan);
 auto io=std::make_shared<Io>();io->memory.assign(bytes,0xc7);io->fail_read=!write_failure;io->fail_write=write_failure;
 Receipt receipt{io,{io->base,bytes,0,71}};Protect p;Gate gate;
 std::array<Gate::View,1> views{{{io->base,bytes,0,71,3,false}}};
 assert(gate.Arm(receipt.range_,views,4096,{&p,Protect::Set,Protect::Notify,Protect::Wait,Protect::Wake})==Gate::ArmResult::Ready);
 assert(gate.Commit());std::vector<uint8_t> linear(plan->Geometry().linear_bytes,0x39);
 assert(!pub->MaterializeRetired(gate,linear,[&](const auto& plan,auto dst){return receipt.ReadPreserved(plan,dst);},
  [&](auto src){return receipt.Write(src);}));
 assert(gate.State()==Gate::Phase::Failed&&!p.rights&&!p.restores);
 for(auto b:io->memory)assert(b==0xc7);
 assert(io->writes==unsigned(write_failure));
}}
''')


if __name__=='__main__':unittest.main()
