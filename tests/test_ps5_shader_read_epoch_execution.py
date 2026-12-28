"""Real hot-cache materialization scope and original runtime word admission."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_shader_dependency_batch_execution as batch
from tests import test_ps5_shader_program_borrow_execution as borrow

ROOT=Path(__file__).resolve().parents[1]

class ShaderReadEpoch(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute

    def runtime_fixture(self):
        text=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        source=batch.ShaderDependencyBatch().runtime_fixture()


        body='''static bool CachedHostReadSelected(){return false;}
 static bool ReadCachedHost(GpuGuestMemoryContext&,uint64_t,void*,size_t){assert(false);return false;}
 static bool CacheGuestAccessLocked(uint64_t,size_t,unsigned){assert(false);return false;}
'''+support.block(text,'    class ShaderReadEpoch {')+';\n'
        body+='static inline thread_local ShaderReadEpoch* active_shader_read_epoch_{};\n'
        body+=support.block(text,'    static std::optional<bool> ReadShaderEpochWord(')+'\n'
        word=support.block(text,'    static bool ReadDword(').replace(
            '#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)','#if 1')
        body+=word+r'''
 static inline unsigned scalar_reads{};
 static bool Read(void* opaque,uint64_t address,void* output,size_t size){
  ++scalar_reads;assert(size==4);auto& c=*static_cast<GpuGuestMemoryContext*>(opaque);
  std::lock_guard copy{copy_mutex_};std::lock_guard lock{g_runtime.mutex};
  auto* mapping=g_runtime.mappings.Find(address,size,LSX4_PS5_GUEST_READ);
  if(!c.Owns(mapping))return false;
  if(!g_active_submit_resource_snapshot || !g_active_submit_resource_snapshot->ReadCaptured(address,output,size))
   memcpy(output,(void*)address,size);
  return true;
 }
'''
        needle='};\nvoid insert('
        assert source.count(needle)==1
        return '#include <optional>\n'+source.replace(needle,body+'\n};\nvoid insert(')

    def test_real_runtime_exact_word_owners_capture_gpu_only_and_scalar_suffix(self):
        self.execute(self.runtime_fixture()+r'''
int main(){insert();GpuGuestMemoryContext c;uint32_t out=99;
 using Epoch=GpuGuestMemoryContext::ShaderReadEpoch;
 {Epoch e{c};assert(Epoch::Begin(&e));
  assert(g_runtime.mutex.try_lock());g_runtime.mutex.unlock(); // lazy before first read
  assert(c.ReadDword(&c,base,&out)&&out==1);
  assert(!g_runtime.mutex.try_lock()&&!GpuGuestMemoryContext::copy_mutex_.try_lock());
  assert(!Epoch::Begin(&e));
  capture.active=true;assert(c.ReadDword(&c,base+28,&out)&&out==18);capture.active=false;
  out=77;assert(!c.ReadDword(&c,base+32,&out)&&out==77);
  for(unsigned i=2;i<64;++i)assert(c.ReadDword(&c,base,&out));
  assert(e.words==64&&e.active);
  assert(c.ReadDword(&c,base,&out)&&out==1&&!e.active&&c.scalar_reads==1);
  Epoch::End(&e);assert(g_runtime.mutex.try_lock());g_runtime.mutex.unlock();
 }
 GpuGuestMemoryContext other;
 {Epoch e{c};assert(Epoch::Begin(&e));assert(c.ReadDword(&c,base,&out));
  assert(c.ReadDword(&other,base,&out));assert(!e.active&&c.scalar_reads==2);}
 assert(g_runtime.mappings.EraseExact(base,sizeof(data),true)==1);insert();
 {Epoch e{c};assert(Epoch::Begin(&e));out=77;assert(!c.ReadDword(&c,base,&out)&&out==77);}
 assert(g_runtime.mappings.EraseExact(base,sizeof(data),true)==1);insert(0);
 GpuGuestMemoryContext gpu;
 {Epoch e{gpu};assert(Epoch::Begin(&e));physical_allowed=false;out=99;
  assert(!gpu.ReadDword(&gpu,base,&out)&&out==99);physical_allowed=true;
  assert(gpu.ReadDword(&gpu,base+28,&out)&&out==8&&physical_reads==2);}
 assert(g_runtime.mappings.EraseExact(base,sizeof(data),true)==1);insert(2);
 GpuGuestMemoryContext denied;capture.active=true;
 {Epoch e{denied};assert(Epoch::Begin(&e));out=99;assert(!denied.ReadDword(&denied,base,&out)&&out==99);}
}
''')

    def test_actual_epoch_blocks_unmap_until_reader_finishes_and_always_releases(self):
        self.execute(self.runtime_fixture()+r'''
int main(){insert();GpuGuestMemoryContext c;bool ok=false;uint32_t out{};block_copy=true;
 std::thread reader([&]{GpuGuestMemoryContext::ShaderReadEpoch e{c};
  assert(decltype(e)::Begin(&e));ok=c.ReadDword(&c,base,&out);});
 while(!entered)std::this_thread::yield();
 std::atomic<bool>started{},mutated{};
 std::thread mutation([&]{started=true;std::lock_guard lock{g_runtime.mutex};
  assert(g_runtime.mappings.EraseExact(base,sizeof(data),true)==1);mutated=true;});
 while(!started)std::this_thread::yield();
 std::this_thread::sleep_for(std::chrono::milliseconds(20));assert(!mutated);
 release_copy=true;reader.join();mutation.join();assert(ok&&out==1&&mutated);
 assert(g_runtime.mutex.try_lock());g_runtime.mutex.unlock();
 assert(GpuGuestMemoryContext::copy_mutex_.try_lock());GpuGuestMemoryContext::copy_mutex_.unlock();
}
''')

    def cache_fixture(self,empty=False):
        source=borrow.ShaderProgramBorrow().cache_fixture()
        needle='namespace Libs::Graphics::ShaderRecompiler {'
        source=source.replace(needle,'bool epoch_active{},expect_epoch{},throw_read{},allow_epoch=true;unsigned begins{},ends{};\n'+needle,1)
        source=source.replace(' return (r.word>>16)==p.specialization;',
                              ' assert(!epoch_active);return (r.word>>16)==p.specialization;')
        source=source.replace(' assert(address==0x123400);',
                              ' if(expect_epoch)assert(epoch_active);if(throw_read)throw 17;assert(address==0x123400);')
        if empty:source=source.replace('reads{1},dynamic_reads','reads{},dynamic_reads')
        return source+r'''
bool begin(void* context){assert(context&&!epoch_active);++begins;
 if(!allow_epoch)return false;epoch_active=true;return true;}
void end(void* context){assert(context&&epoch_active);epoch_active=false;++ends;}
void configure(Fixture& f){f.request.shader_read_epoch_context=&f.memory;
 f.request.begin_shader_read_epoch=begin;f.request.end_shader_read_epoch=end;}
'''

    def test_actual_inner_cache_repeated_fresh_bindings_scope_off_refusal_and_exceptions(self):
        self.execute(self.cache_fixture()+r'''
int main(){Fixture f;configure(f);expect_epoch=true;
 for(unsigned i=0;i<500;++i){f.request.user_data[0]=i;f.memory.word=0x90000+i;
  Result result;unsigned lds{};Gen5ShaderReuseCache::BorrowedProgram owner;
  assert(f.cache.Find(f.request,result,lds,owner));
  assert(result.resources.dynamic==i&&result.resources.word==f.memory.word&&!epoch_active);}
 assert(begins==500&&ends==500&&Program::copies==0);
 auto find=[&]{Result r;unsigned lds{};Gen5ShaderReuseCache::BorrowedProgram b;return f.cache.Find(f.request,r,lds,b);};
 f.memory.allowed=false;assert(!find()&&!epoch_active&&ends==501);f.memory.allowed=true;
 throw_read=true;try{find();assert(false);}catch(int value){assert(value==17);}
 assert(!epoch_active&&ends==502);throw_read=false;
 allow_epoch=false;expect_epoch=false;assert(find()&&!epoch_active&&ends==502&&begins==503);
 f.request.end_shader_read_epoch=nullptr;assert(find()&&begins==503);
 f.request.end_shader_read_epoch=end;f.request.shader_read_epoch_context=nullptr;assert(find()&&begins==503);
}
''')
        self.execute(self.cache_fixture(empty=True)+r'''
int main(){Fixture f;configure(f);Result r;unsigned lds{};Gen5ShaderReuseCache::BorrowedProgram b;
 assert(f.cache.Find(f.request,r,lds,b)&&!begins&&!ends&&!epoch_active);}
''')

    def test_scope_only_wraps_warm_materialization_not_cold_compile_or_old_ps4(self):
        source=(ROOT/'src/executor/ps5_desktop/gen5_compute_recompiler.cpp').read_text()
        cache=support.block(source,'class Gen5ShaderReuseCache {')
        self.assertLess(cache.index('Gen5ShaderReadEpochScope epoch'),cache.index('materialized = IR::MaterializeResources'))
        self.assertIn('const bool specialized = materialized &&',cache)
        self.assertIn('IR::ValidateResourceSpecialization(entry.compiled.program, resources, &error)',cache)
        self.assertIn('if (!specialized) continue;',cache)
        self.assertIn('!entry.compiled.program.srt.reads.empty()',cache)
        self.assertNotIn('Gen5ShaderReadEpochScope',support.block(source,'bool TryCompileGen5Compute('))
        runtime=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        self.assertEqual(runtime.count('.begin_shader_read_epoch = &GpuGuestMemoryContext::ShaderReadEpoch::Begin'),2)
        self.assertEqual(runtime.count('.end_shader_read_epoch = &GpuGuestMemoryContext::ShaderReadEpoch::End'),2)
        self.assertIn('epoch->words >= 64u',runtime)

if __name__=='__main__':unittest.main(verbosity=2)
