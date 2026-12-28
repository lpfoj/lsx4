import re
"""Execute actual DMA packet layout, admission and host-order bridge bodies."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.test_pm4_host_completion_order_execution import PRELUDE, extract, compiler_command
from tests.test_pm4_event_host_order_execution import PACKETS

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'funnel-arm/src/video_core/amdgpu/liverpool.cpp'

class GdsFill(unittest.TestCase):
    def test_cp_sync_retains_current_fill_until_closed_host_boundary(self):
        source=SOURCE.read_text()
        prelude=PRELUDE.replace('struct Liverpool {','struct PM4DmaData;\nstruct Liverpool {').replace(
            'void OrderGpuWorkAfterCompletionForExecutor(u64,u32);',
            'void OrderGpuWorkAfterCompletionForExecutor(u64,u32);\n'
            'void RecordGpuOnlyGdsFillForExecutor(const PM4DmaData&,u32);\n'
            'u64 ArmGpuCompletionTickForExecutor(){return r.scheduler.current_tick;}')
        packets=(ROOT/'funnel-arm/src/video_core/amdgpu/pm4_cmds.h').read_text()
        declarations='\n'.join(extract(packets,sig)+';' for sig in
            ['enum class DmaDataDst','enum class DmaDataSrc','struct PM4DmaData'])
        code=prelude+'#include <bit>\n'+PACKETS+r'''
using PM4Type3Header=u32;using VAddr=u64;
template<unsigned S,unsigned N,class T> using BitField=Field<S,N,T>;
'''+declarations
        for sig in ['static bool ExecutorCanRecordAfterGdsCpSync(',
                    'void Liverpool::OrderGpuWorkAfterCompletionForExecutor(',
                    'void Liverpool::RecordGpuOnlyGdsFillForExecutor(',
                    'void Liverpool::SynchronizePm4HostAccessForExecutor(']:
            code+=extract(source,sig)
        code+=r'''
int main(){
 for(auto op:{PM4ItOpcode::Nop,PM4ItOpcode::WaitRegMem,PM4ItOpcode::IndirectBuffer,
              PM4ItOpcode::WriteData,PM4ItOpcode::EventWriteEop,PM4ItOpcode::DmaData,
              static_cast<PM4ItOpcode>(1000)})
  require(!ExecutorCanRecordAfterGdsCpSync(op),"unknown/host operation escaped CP_SYNC");
 for(auto op:{PM4ItOpcode::DrawIndex2,PM4ItOpcode::DrawIndexAuto,
              PM4ItOpcode::DispatchDirect,PM4ItOpcode::SetContextReg})
  require(ExecutorCanRecordAfterGdsCpSync(op),"pure GPU continuation blocked");
 for(u32 q:{0u,1u,56u})for(u32 sync:{0u,1u}){
  Liverpool p;int oldLabel=0,fill=0;
  p.pending[5].push_back([&]{oldLabel=1;});
  p.OrderGpuWorkAfterCompletionForExecutor(5,q);
  std::array<u32,7> words{0,0x44104000u|(sync<<31),42,0,0,0,4};
  auto dma=std::bit_cast<PM4DmaData>(words);
  p.pending[10].push_back([&]{fill=42;});
  p.RecordGpuOnlyGdsFillForExecutor(dma,q);
  require(p.flushes==0&&fill==0&&oldLabel==0,"GPU recording blocked host");
  require(p.executor_pm4_gds_cp_sync_pending[q]==(sync!=0),"CP_SYNC not retained");
  require(p.executor_pm4_host_completion_ticks[q]==(sync?10:5),"lost or stale fill tick");
  p.SynchronizePm4HostAccessForExecutor(q);
  require(oldLabel==1&&fill==(sync?42:0),"host observation overtook fill/old sidecar");
  require(!p.executor_pm4_gds_cp_sync_pending[q],"stale CP dependency");
  require(p.executor_pm4_host_completion_ticks[(q+1)%57]==0,"queue leakage");
 }
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-gds-cpsync-') as folder:
            folder=Path(folder);cpp=folder/'test.cpp';exe=folder/'test.exe';cpp.write_text(code)
            compiler,env,msvc=compiler_command()
            args=compiler+([str(cpp),'/Fe:'+str(exe),'/Fo:'+str(folder/'test.obj')] if msvc
                           else [str(cpp),'-o',str(exe)])
            result=subprocess.run(args,cwd=folder,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            result=subprocess.run([str(exe)],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        for queue,words in [('0','packet_words'),('vqid + 1','packet_total_words')]:
            self.assertIn(f'executor_pm4_gds_cp_sync_pending[{queue}] &&',source)
            self.assertIn(f'RecordGpuOnlyGdsFillForExecutor(*dma_data, {queue});',source)
            self.assertIn(f'ExecutorGpuOnlyGdsFillPacket(header, {words})',source)

    def test_dma_shape_diagnostics_are_bounded_read_only_and_cover_all_buckets(self):
        source=SOURCE.read_text()
        packets=(ROOT/'funnel-arm/src/video_core/amdgpu/pm4_cmds.h').read_text()
        declarations='\n'.join(extract(packets,sig)+';' for sig in
            ['enum class DmaDataDst','enum class DmaDataSrc','struct PM4DmaData'])
        logger=r'''
std::vector<std::string> diagnostic_lines;
template<typename... T> void __android_log_print(int,const char*,const char* format,T... args) {
 char line[1024];std::snprintf(line,sizeof(line),format,args...);diagnostic_lines.emplace_back(line);
}
'''
        code='#include <cstdio>\n#include <bit>\n'+PRELUDE.replace(
            'template<typename...T> void __android_log_print(T...){}',logger)+PACKETS+r'''
using PM4Type3Header=u32;using VAddr=u64;
template<unsigned S,unsigned N,class T> using BitField=Field<S,N,T>;
bool diagnostic_enabled=false;
bool ExecutorPm4HostWaitDiagnosticEnabled() { return diagnostic_enabled; }
'''+declarations+extract(source,'static void ExecutorRecordPm4HostDmaShape(')+r'''
int main() {
 ExecutorRecordPm4HostDmaShape(PM4ItOpcode::DmaData,nullptr,7,false);
 require(diagnostic_lines.empty(),"disabled logger touched packet");
 diagnostic_enabled=true;
 for(bool compute:{false,true}) for(u32 src=0;src<4;++src)
 for(u32 dst=0;dst<4;++dst) for(u32 cp=0;cp<2;++cp) {
  std::array<u32,7> words{0,(src<<29)|(dst<<20)|(cp<<31),42,0,0,0,32};
  auto packet=std::bit_cast<PM4DmaData>(words);
  auto* h=reinterpret_cast<PM4Header*>(&packet);
  auto before=diagnostic_lines.size();
  ExecutorRecordPm4HostDmaShape(PM4ItOpcode::WriteData,h,7,compute);
  for(size_t n:{0,1,6,8}) ExecutorRecordPm4HostDmaShape(PM4ItOpcode::DmaData,h,n,compute);
  require(diagnostic_lines.size()==before,"invalid packet logged");
  for(int i=0;i<128;++i) ExecutorRecordPm4HostDmaShape(PM4ItOpcode::DmaData,h,7,compute);
  require(diagnostic_lines.size()==before+2,"not first/every128 per independent bucket");
  const auto& line=diagnostic_lines.back();
  require(line.find(compute?"engine=compute":"engine=graphics")!=std::string::npos,"queue");
  require(line.find("srcSel="+std::to_string(src))!=std::string::npos,"source");
  require(line.find("dstSel="+std::to_string(dst))!=std::string::npos,"destination");
  require(line.find("cpSync="+std::to_string(cp))!=std::string::npos,"cp sync");
  require(line.find("calls=128")!=std::string::npos,"count");
  require(line.find("minBytes=32 maxBytes=32")!=std::string::npos,"size");
  require(std::bit_cast<std::array<u32,7>>(packet)==words,"diagnostic changed packet");
 }
 require(diagnostic_lines.size()==128,"bucket coverage");
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-dma-shape-') as folder:
            folder=Path(folder);cpp=folder/'test.cpp';exe=folder/'test.exe';cpp.write_text(code)
            compiler,env,msvc=compiler_command()
            args=compiler+([str(cpp),'/Fe:'+str(exe),'/Fo:'+str(folder/'test.obj')] if msvc
                           else [str(cpp),'-o',str(exe)])
            result=subprocess.run(args,cwd=folder,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            result=subprocess.run([str(exe)],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_fill_emits_ordered_barriers_without_changing_legacy_mask(self):
        source=(ROOT/'funnel-arm/src/video_core/buffer_cache/buffer.cpp').read_text()
        code=r'''
#include <cstdint>
#include <vector>
#include <stdexcept>
using u64=uint64_t; using u32=uint32_t;
void require(bool value,const char* message) { if(!value)throw std::runtime_error(message); }
#define ASSERT_MSG(value,...) require(value,"alignment")
namespace vk {
struct AccessFlagBits2 { enum { eMemoryRead=1, eMemoryWrite=2, eTransferWrite=4 }; };
using AccessFlags2=unsigned;
struct PipelineStageFlagBits2 { enum { eAllCommands=1, eTransfer=2 }; };
struct DependencyFlagBits { enum { eByRegion=1 }; };
struct BufferMemoryBarrier2 {
 unsigned srcStageMask,srcAccessMask,dstStageMask,dstAccessMask;
 u64 buffer,offset,size;
};
struct DependencyInfo {
 unsigned dependencyFlags,bufferMemoryBarrierCount;
 const BufferMemoryBarrier2* pBufferMemoryBarriers;
};
}
namespace Vulkan { struct Scheduler { enum class EndRenderingReason { BufferFill }; }; }
struct CommandBuffer {
 std::vector<int>* events;
 std::vector<vk::BufferMemoryBarrier2>* barriers;
 void pipelineBarrier2(vk::DependencyInfo info) const {
  require(info.bufferMemoryBarrierCount==1,"one barrier required");
  events->push_back(2);barriers->push_back(*info.pBufferMemoryBarriers);
 }
 void fillBuffer(u64 b,u64 offset,u32 size,u32 value) const {
  require(b==7&&offset==4&&size==16&&value==42,"fill payload changed");events->push_back(3);
 }
};
struct Scheduler {
 std::vector<int> events;std::vector<vk::BufferMemoryBarrier2> barriers;
 void EndRendering(Vulkan::Scheduler::EndRenderingReason) { events.push_back(1); }
 ::CommandBuffer CommandBuffer() { return {&events,&barriers}; }
};
struct Buffer { Scheduler* scheduler;u64 buffer=7;void Fill(u64,u32,u32,bool); };
''' + extract(source,'void Buffer::Fill(') + r'''
int main() {
 for(bool enabled:{false,true}) {
  Scheduler s;Buffer b{&s};b.Fill(4,16,42,enabled);
  require(s.events==std::vector<int>({1,2,3,2}),"render/end/barrier/fill order");
  require(s.barriers[0].srcAccessMask==(enabled?3u:1u),"WAW or legacy access mask");
  require(s.barriers[0].srcStageMask==1&&s.barriers[0].dstStageMask==2,
          "pre-barrier stage scope");
  require(s.barriers[0].dstAccessMask==4,"fill write not ordered");
  require(s.barriers[1].srcAccessMask==4&&s.barriers[1].dstAccessMask==3,
          "later read/write dependency removed");
  for(auto barrier:s.barriers) require(barrier.buffer==7&&barrier.offset==4&&barrier.size==16,
                                      "barrier range changed");
 }
 Scheduler s;Buffer b{&s};b.Fill(0,0,0,true);require(s.events.empty(),"zero fill emitted work");
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-gds-barrier-') as folder:
            folder=Path(folder);cpp=folder/'test.cpp';exe=folder/'test.exe'
            cpp.write_text(code)
            compiler,env,msvc=compiler_command()
            args=compiler+([str(cpp),'/Fe:'+str(exe),'/Fo:'+str(folder/'test.obj')] if msvc
                           else [str(cpp),'-o',str(exe)])
            result=subprocess.run(args,cwd=folder,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            result=subprocess.run([str(exe)],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_production_packet_matrix_and_deferred_host_boundary(self):
        source = SOURCE.read_text()
        packets = (ROOT/'funnel-arm/src/video_core/amdgpu/pm4_cmds.h').read_text()
        declarations = '\n'.join(extract(packets, signature)+';' for signature in
            ['enum class DmaDataDst', 'enum class DmaDataSrc', 'struct PM4DmaData'])
        code = PRELUDE + '#include <bit>\n' + PACKETS + r'''
using PM4Type3Header = u32;
using VAddr = u64;
template<unsigned S, unsigned N, class T> using BitField = Field<S, N, T>;
bool enabled = false;
bool ExecutorGpuOnlyGdsFillEnabled() { return enabled; }
''' + declarations + extract(source,'static bool ExecutorGpuOnlyGdsFillPacket(')
        code += 'bool ExecutorDeferredOcclusionQueryDumpEnabled() { return false; }\n'
        code += 'bool ExecutorGpuGdsDmaPacket(const PM4Header*, size_t) { return false; }\n'
        code += 'bool ExecutorInertRegisterDmaPacket(const PM4Header*, size_t) { return false; }\n'
        code += extract(source,'static bool ExecutorPm4UsesHostMemory(')
        code += extract(source,'void Liverpool::OrderGpuWorkAfterCompletionForExecutor(')
        code += extract(source,'void Liverpool::SynchronizePm4HostAccessForExecutor(')
        code += r'''
int main() {
 static_assert(sizeof(PM4DmaData) == 7*sizeof(u32));
 std::array<u32,7> words{0, (2u<<29)|(1u<<20), 0x12345678, 0, 0, 0, 32};
 auto test = [&](std::array<u32,7> raw, bool expected) {
  auto packet=std::bit_cast<PM4DmaData>(raw);
  auto* h=reinterpret_cast<PM4Header*>(&packet);
  require(ExecutorGpuOnlyGdsFillPacket(h,7)==expected, "incorrect DMA admission");
  for(bool compute:{false,true}) {
   require(ExecutorPm4UsesHostMemory(PM4ItOpcode::DmaData,h,7,compute)==!expected,
           "DMA route bypassed or added host boundary incorrectly");
  }
 };
 test(words,false);
 require(!ExecutorGpuOnlyGdsFillPacket(nullptr,7), "OFF touched null packet");
 enabled=true;
 require(!ExecutorGpuOnlyGdsFillPacket(nullptr,7), "null admission");
 auto base=std::bit_cast<PM4DmaData>(words);
 for(size_t n:{0,1,6,8,100}) require(!ExecutorGpuOnlyGdsFillPacket(
     reinterpret_cast<PM4Header*>(&base),n),"partial or oversized admission");
 test(words,true);
 for(u32 src=0;src<4;++src) for(u32 dst=0;dst<4;++dst) for(u32 cp=0;cp<2;++cp) {
  auto raw=words;raw[1]=(src<<29)|(dst<<20)|(cp<<31);
  test(raw,src==2&&dst==1);
 }
 for(u32 bit:{0,12,13,15,24,25,27}) {auto raw=words;raw[1]|=1u<<bit;test(raw,false);}
 for(u32 bit:{1,2,3,4,5,6,7,8,9,10,11,16,17,18,19,22,23,28}) {
  auto raw=words;raw[1]|=1u<<bit;test(raw,false);
 }
 for(u32 cp:{0u,1u}) for(u32 srcCache=0;srcCache<4;++srcCache)
 for(u32 dstCache=0;dstCache<4;++dstCache) {
  auto raw=words;raw[1]|=(cp<<31)|(srcCache<<13)|(dstCache<<25);
  test(raw,(srcCache==0||srcCache==2)&&(dstCache==0||dstCache==2));
 }
 {auto raw=words;raw[1]=0xc4104000u;raw[6]=4;test(raw,true);}
 for(u32 high:{3,5}) {auto raw=words;raw[high]=1;test(raw,false);}
 for(u32 command:{0u,1u,3u,65540u,0x200020u,0x80000020u}) {
  auto raw=words;raw[6]=command;test(raw,false);
 }
 for(u32 offset:{1u,65508u,65536u,0xfffffffcu}) {auto raw=words;raw[4]=offset;test(raw,false);}
 {auto raw=words;raw[4]=65504;test(raw,true);}
 {auto raw=words;raw[6]=65536;test(raw,true);}
 for(u32 q:{0u,1u,56u}) {
  Liverpool p;int label=0;
  p.pending[5].push_back([&]{label=42;});p.OrderGpuWorkAfterCompletionForExecutor(5,q);
  require(!ExecutorPm4UsesHostMemory(PM4ItOpcode::DmaData,
          reinterpret_cast<PM4Header*>(&base),7,q!=0),"GPU fill not admitted");
  require(p.flushes==0&&label==0&&p.executor_pm4_host_completion_ticks[q]==5,
          "fill consumed pending CPU dependency");
  require(p.r.barriers==std::vector<u64>{5},"original GPU ordering disappeared");
  if(ExecutorPm4UsesHostMemory(PM4ItOpcode::WriteData,nullptr,0,q!=0))
      p.SynchronizePm4HostAccessForExecutor(q);
  require(label==42&&p.r.scheduler.waits==std::vector<u64>{5},"host release overtook sidecar");
  label=0;p.FlushGpuCompletionBatchForExecutor(true,true);p.r.scheduler.WaitRetirement(5);
  require(label==0,"late callback overwrote newer host write");
 }
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-gds-fill-') as folder:
            folder=Path(folder);cpp=folder/'test.cpp';exe=folder/'test.exe'
            cpp.write_text(code)
            compiler,env,msvc=compiler_command()
            args=compiler+([str(cpp),'/Fe:'+str(exe),'/Fo:'+str(folder/'test.obj')] if msvc
                           else [str(cpp),'-o',str(exe)])
            result=subprocess.run(args,cwd=folder,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            result=subprocess.run([str(exe)],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_default_off_and_gpu_route_still_executes(self):
        source=SOURCE.read_text()
        gate=extract(source,'static bool ExecutorGpuOnlyGdsFillEnabled(')
        for token in ('!defined(LSX4_PS5_DESKTOP_PATH)', 'g_game_serial.empty()',
                      'TitleScopedOptimizationMarkerEnabled', 'return false;'):
            self.assertIn(token,gate)
        classifier=extract(source,'static bool ExecutorGpuOnlyGdsFillPacket(')
        for forbidden in ('executor_pm4_host_completion_ticks', 'WaitRetirement(', 'Flush('):
            self.assertNotIn(forbidden,classifier)
        self.assertIn('rasterizer->FillBuffer(dma_data->dst_addr_lo, dma_data->NumBytes(),',source)
        cache=(ROOT/'funnel-arm/src/video_core/buffer_cache/buffer_cache.cpp').read_text()
        fill=extract(cache,'void BufferCache::FillBuffer(')
        self.assertIn('gds_buffer.Fill(gds_buffer.Offset(address), num_bytes, value, order_previous_gds_writes);',fill)
        self.assertIn('DataShareBufferSize = 64_KB;',cache)
        buffer=(ROOT/'funnel-arm/src/video_core/buffer_cache/buffer.cpp').read_text()
        gpu_fill=extract(buffer,'void Buffer::Fill(')
        self.assertIn('.srcAccessMask = previous_access',gpu_fill)
        self.assertIn('order_previous_writes\n            ? vk::AccessFlagBits2::eMemoryRead | vk::AccessFlagBits2::eMemoryWrite',gpu_fill)
        self.assertIn(': vk::AccessFlags2{vk::AccessFlagBits2::eMemoryRead}',gpu_fill)
        self.assertLess(gpu_fill.index('const vk::BufferMemoryBarrier2 pre_barrier'),gpu_fill.index('cmdbuf.fillBuffer'))

        self.assertEqual(len(re.findall(r'true,\s*ExecutorGpuOnlyGdsFillEnabled\(\)\s*\|\|\s*ExecutorGpuGdsDmaEnabled\(\)\);',source)),2)
