"""Real cache aliases, fresh specialization, bounded last-owner credits."""
import unittest
from tests import test_ps5_shader_program_borrow_execution as support


class ImmutableShaderArtifact(support.ShaderProgramBorrow):
    def test_actual_cache_alias_no_spirv_or_ir_copy_and_survives_eviction(self):
        self.execute(self.cache_fixture()+r'''
int main(){Fixture f;
 std::shared_ptr<const std::vector<uint32_t>> spirv,code;
 f.request.immutable_spirv_output=&spirv;f.request.immutable_code_output=&code;
 for(unsigned i=0;i<100;++i){
  f.request.user_data[0]=i;f.memory.word=0x90000|i;
  Result r;unsigned lds{};Gen5ShaderReuseCache::BorrowedProgram borrowed;
  assert(f.cache.Find(f.request,r,lds,borrowed));
  assert(r.spirv.empty()&&r.program.blocks.empty());
  assert(*spirv==f.original.spirv&&std::equal(code->begin(),code->end(),f.code.begin()));
  assert(r.resources.word==f.memory.word&&r.resources.dynamic==i&&Program::copies==0);
 }
 auto original=spirv;auto original_code=code;
 for(unsigned i=1;i<20;++i){
  f.original.spirv={0x7230203,i,999};f.original.program.specialization=100+i;
  f.cache.Insert(f.request,f.original,1024);
 }
 assert((*original)[1]==123&&original->size()==3&&(*original_code)[3]==4);
 // The old entry is no longer indexed; an external pin is not cache authority.
 f.memory.word=0x90000;
 Result r;unsigned lds{};Gen5ShaderReuseCache::BorrowedProgram b;
 assert(!f.cache.Find(f.request,r,lds,b));
 f.memory.word=(119u<<16)|7;f.request.user_data[0]=987;
 assert(f.cache.Find(f.request,r,lds,b)&&r.spirv.empty());
 assert((*spirv)[1]==19&&r.resources.word==f.memory.word&&r.resources.dynamic==987);
}
''')

    def test_credits_remain_until_last_alias_and_failed_move_refunds(self):
        self.execute(self.cache_fixture()+r'''
struct Throwing {Throwing()=default;Throwing(Throwing&&){throw 7;}};
int main(){
 Gen5PinnedCacheBudget budget(64,2);
 auto a=budget.Make(std::vector<unsigned>{1,2,3},32);
 auto b=budget.Make(std::vector<unsigned>{4,5,6},32);
 assert(a&&b&&!budget.CanAdmit(1));
 std::shared_ptr<const unsigned> alias{a,&a->at(1)};a.reset();
 assert(budget.Live().first==64&&!budget.Make(std::vector<unsigned>{7},1));
 b.reset();assert(budget.Live().first==32&&*alias==2);
 alias.reset();assert(budget.Live()==std::make_pair(size_t{0},size_t{0}));
 try{auto bad=budget.Make(Throwing{},32);assert(false);}catch(int v){assert(v==7);}
 assert(budget.Live()==std::make_pair(size_t{0},size_t{0}));
 auto c=budget.Make(std::vector<unsigned>{8},64);assert(c&&!budget.CanAdmit(1));
}
''')

    def test_concurrent_budget_and_owner_outliving_cache(self):
        self.execute(self.cache_fixture()+r'''
int main(){
 Gen5PinnedCacheBudget budget(128,4);std::atomic<unsigned> done{};
 std::vector<std::thread> workers;
 for(unsigned n=0;n<8;++n)workers.emplace_back([&]{for(unsigned i=0;i<1000;++i){
  auto p=budget.Make(std::vector<unsigned>{i},32);
  auto live=budget.Live();assert(live.first<=128&&live.second<=4);
  if(p){auto q=p;assert(q->at(0)==i);++done;}
 }});
 for(auto& t:workers)t.join();assert(done>0&&budget.Live().first==0);
 std::shared_ptr<const std::vector<unsigned>> survivor;
 {Gen5PinnedCacheBudget temporary(32,1);survivor=temporary.Make(std::vector<unsigned>{17},32);}
 assert(survivor->at(0)==17);survivor.reset();
}
''')

    def test_shared_dependency_is_full_window_and_every_resource_stays_fresh(self):
        header = support.ROOT/'src/executor/ps5_desktop/shader_compile_dependencies.h'
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+header.as_posix()+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
struct Memory {unsigned value=9,reads{};bool allowed=true;};
bool read(void* opaque,uint64_t,uint32_t* out){auto& m=*static_cast<Memory*>(opaque);
 ++m.reads;if(!m.allowed)return false;*out=m.value;return true;}
int main(){
 Memory m;std::vector<uint32_t> source{1,2,3,4};
 auto code=std::make_shared<const std::vector<uint32_t>>(source);
 ShaderCompileDependencies d;ShaderCompileDependencies::Capture c{d,read,&m};unsigned value{};
 assert(c.Read(&c,0x1000,&value));d.SetCodeShared(source,code);code.reset();
 assert(d.Matches(source,read,&m)&&m.reads==2);
 ++source[3];assert(!d.Matches(source,read,&m));--source[3];
 ++m.value;assert(!d.Matches(source,read,&m));--m.value;
 m.allowed=false;assert(!d.Matches(source,read,&m));m.allowed=true;
 // A certified instruction prefix cannot substitute the wrong trailing bytes.
 auto wrong=std::make_shared<const std::vector<uint32_t>>(std::vector<uint32_t>{1,2,3,99});
 d.SetCodeShared(source,wrong);assert(d.Matches(source,read,&m));
 auto altered=source;altered[3]=99;assert(!d.Matches(altered,read,&m));
 d.SetCode(source);assert(d.Matches(source,read,&m));
}
''')


if __name__=='__main__':unittest.main()
