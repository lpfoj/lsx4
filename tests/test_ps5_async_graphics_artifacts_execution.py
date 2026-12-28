"""Execute the real bounded CPU-only asynchronous final-artifact cache."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
PREAMBLE = r'''
#define LSX4_PS5_DESKTOP_PATH 1
#include "gen5_async_graphics_artifacts.h"
#include <atomic>
#include <cassert>
#include <chrono>
#include <stdexcept>
using namespace Lsx4::Ps5Desktop;
std::mutex gate_mutex;
std::condition_variable gate;
std::atomic<unsigned> calls{},entered{},block_word{},mode{};
std::thread::id caller;
namespace Lsx4::Ps5Desktop {
bool OptimizeGen5SpirvCandidate(std::span<const uint32_t> code,std::vector<uint32_t>& out,std::string&) {
 assert(std::this_thread::get_id()!=caller);++calls;++entered;
 {std::unique_lock lock(gate_mutex);gate.wait(lock,[&]{return !block_word||block_word==code.back()+1000;});}
 if(mode==1)throw std::runtime_error("refusal");
 if(mode==2)return false;
 out.assign(code.begin(),code.end());out.back()+=100;
 if(mode==3)out.resize(code.size()+100);
 return true;
}
}
std::vector<uint32_t> code(unsigned tag){return {0x07230203,0x10000,0,100,0,tag};}
void release(){std::lock_guard lock(gate_mutex);block_word=0;gate.notify_all();}
template<class F>void await(F ready){
 const auto end=std::chrono::steady_clock::now()+std::chrono::seconds(10);
 while(!ready()){assert(std::chrono::steady_clock::now()<end);std::this_thread::yield();}}
Gen5AsyncGraphicsArtifacts::Pin ready(Gen5AsyncGraphicsArtifacts& cache,const std::vector<uint32_t>& c){
 Gen5AsyncGraphicsArtifacts::Pin p;await([&]{p=cache.FindOrQueue(c);return bool(p);});return p;}
'''


class AsyncGraphicsArtifacts(unittest.TestCase):
    def execute(self, body):
        compiler, env, msvc = support.compiler_command()
        include = ROOT/'src/executor/ps5_desktop'
        with tempfile.TemporaryDirectory(prefix='lsx4-async-artifacts-') as directory:
            source, exe = Path(directory)/'test.cpp', Path(directory)/'test.exe'
            source.write_text(PREAMBLE + body)
            cmd = compiler + (['/I'+str(include), str(source), '/Fe:'+str(exe)] if msvc else
                              ['-pthread', '-I', str(include), str(source), '-o', str(exe)])
            built = subprocess.run(cmd, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stdout+built.stderr)
            ran = subprocess.run([str(exe)], capture_output=True, text=True, timeout=25)
            self.assertEqual(ran.returncode, 0, ran.stdout+ran.stderr)

    def test_blocked_optimizer_never_blocks_request_and_owns_exact_original(self):
        self.execute(r'''
int main(){caller=std::this_thread::get_id();block_word=1;Gen5AsyncGraphicsArtifacts cache;
 auto original=code(7),saved=original;
 for(unsigned i=0;i<500;++i)assert(!cache.FindOrQueue(saved,false));
 assert(cache.Stats().queued==0&&calls==0&&cache.OwnedBytes()==0);
 assert(!cache.FindOrQueue(original));await([]{return entered==1;});
 // The actual optimizer is blocked. These calls MUST still return immediately;
 // the executable timeout detects any wait on compilation or the worker lock.
 for(unsigned i=0;i<500;++i)assert(!cache.FindOrQueue(saved));
 assert(cache.Stats().queued==1&&calls==1);
 original.back()=99;original.clear();original.shrink_to_fit();release();
 auto pin=ready(cache,saved);assert(pin->original==saved&&pin->optimized.back()==107);
 for(unsigned i=0;i<500;++i)assert(cache.FindOrQueue(saved)==pin);
 assert(calls==1&&cache.OwnedBytes()<=cache.ByteLimit);cache.Close();
 assert(!cache.FindOrQueue(saved)&&pin->optimized.back()==107&&cache.OwnedBytes()>0);
 pin.reset();assert(cache.OwnedBytes()==0);
}
''')

    def test_whole_stage_set_fallback_until_all_final_artifacts_ready(self):
        self.execute(r'''
int main(){caller=std::this_thread::get_id();block_word=1001;Gen5AsyncGraphicsArtifacts cache;
 auto vs=code(1),ps=code(2);std::array<std::span<const uint32_t>,2> modules{vs,ps};
 auto first=RequestGen5FinalGraphicsArtifacts(&cache,modules);assert(!first.Ready());
 await([&]{return cache.Stats().completed==1&&entered==2;});
 auto mixed=RequestGen5FinalGraphicsArtifacts(&cache,modules);
 assert(!mixed.Ready()&&mixed.pins[0]&&!mixed.pins[1]);
 assert(mixed.Code(0,vs).data()==vs.data()&&mixed.Code(1,ps).data()==ps.data());
 release();Gen5FinalGraphicsArtifacts final;
 await([&]{final=RequestGen5FinalGraphicsArtifacts(&cache,modules);return final.Ready();});
 assert(final.Code(0,vs).back()==101&&final.Code(1,ps).back()==102&&calls==2);
 cache.Close();assert(final.Code(0,vs).back()==101); // No raw cache/device lifetime.
 assert(!RequestGen5FinalGraphicsArtifacts(nullptr,modules).Ready());
}
''')

    def test_pending_bound_evicted_pin_bytes_and_shutdown(self):
        self.execute(r'''
int main(){caller=std::this_thread::get_id();
 {block_word=1;Gen5AsyncGraphicsArtifacts cache(OptimizeGen5SpirvCandidate,2);
  for(unsigned repeat=0;repeat<100;++repeat)for(unsigned i=1;i<70;++i)cache.FindOrQueue(code(i));
  assert(cache.Stats().queued==2&&cache.OwnedBytes()<=cache.ByteLimit);
  await([]{return entered==1;});release();cache.Close();assert(cache.OwnedBytes()==0);}
 {Gen5AsyncGraphicsArtifacts cache(OptimizeGen5SpirvCandidate,2,96);
  auto a=ready(cache,code(1)),b=ready(cache,code(2));assert(cache.OwnedBytes()==96);
  auto queued=cache.Stats().queued;assert(!cache.FindOrQueue(code(3)));
  assert(cache.Stats().queued==queued&&cache.OwnedBytes()==96);
  // Lookup eviction cannot reclaim quota under an in-use immutable pin.
  cache.Close();assert(cache.OwnedBytes()==96);a.reset();b.reset();assert(cache.OwnedBytes()==0);}
}
''')

    def test_refusal_exception_expansion_and_exact_code_change(self):
        self.execute(r'''
int main(){caller=std::this_thread::get_id();
 for(unsigned kind=1;kind<=3;++kind){mode=kind;Gen5AsyncGraphicsArtifacts cache;
  auto c=code(kind),saved=c;cache.FindOrQueue(c);await([&]{return cache.Stats().completed==1;});
  for(unsigned i=0;i<100;++i)assert(!cache.FindOrQueue(c));
  assert(cache.Stats().queued==1&&cache.Stats().failed==1&&c==saved);}
 mode=0;Gen5AsyncGraphicsArtifacts cache;auto a=ready(cache,code(1));auto b=ready(cache,code(2));
 assert(a!=b&&a->optimized.back()==101&&b->optimized.back()==102&&cache.Stats().queued==2);
 std::vector<uint32_t> malformed{0,1,2,3,4},huge(cache.MaxWords+1,0x07230203);
 assert(!cache.FindOrQueue(malformed)&&!cache.FindOrQueue(huge)&&cache.Stats().queued==2);
 Gen5AsyncGraphicsArtifacts disabled(nullptr);assert(!disabled.FindOrQueue(code(1)));
}
''')

    def test_presenter_only_queues_after_complete_key_and_shape_consumers(self):
        text = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        gfx = support.block(text, 'bool ExecuteVulkanGen5Graphics(')
        module = support.block(gfx, '    const auto create_module =')
        self.assertNotIn('Optimiz', module)
        self.assertNotIn('SelectGen5FinalGraphicsArtifact', gfx)
        queue = gfx.index('RequestGen5FinalGraphicsArtifacts(')
        for consumer in ('LowerGen5PositionRect(', 'ZeroGen5UnwrittenFragmentInputs(', 'MakeGen5GraphicsPipelineKey('):
            self.assertLess(gfx.index(consumer), queue)
        self.assertIn('if (bundle_key_ready && presenter.final_graphics_artifact_optimization)', gfx)
        self.assertIn('SetGen5GraphicsPipelineArtifactPolicy(bundle_key, final_artifacts.Ready())', gfx)
        self.assertIn('std::span(original_modules).first(stages.size()), false)', gfx)
        miss = support.block(gfx, '        if (bundle_key_ready && !pipeline_bundle && presenter.final_graphics_artifact_optimization &&')
        self.assertIn('std::span(original_modules).first(stages.size()), true)', miss)
        self.assertLess(gfx.index('pipeline_bundle = presenter.graphics_pipeline_bundles.Find('),gfx.index(miss))
        self.assertIn('optimized_ready ? final_artifacts.Code(2,', gfx)
        destroy = support.block(text, 'void DestroyPresenter(')
        self.assertLess(destroy.index('graphics_artifact_worker.reset()'), destroy.index('vkDestroyDevice('))


if __name__ == '__main__':
    unittest.main()
