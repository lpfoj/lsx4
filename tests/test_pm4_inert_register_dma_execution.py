"""Execute production exact no-op admission and retain delayed host publication."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.test_pm4_host_completion_order_execution import PRELUDE, extract, compiler_command
from tests.test_pm4_event_host_order_execution import PACKETS

ROOT = Path(__file__).resolve().parents[1]

class InertRegisterDma(unittest.TestCase):
    def test_exact_packet_and_next_host_boundary(self):
        source = (ROOT/'funnel-arm/src/video_core/amdgpu/liverpool.cpp').read_text()
        packets = (ROOT/'funnel-arm/src/video_core/amdgpu/pm4_cmds.h').read_text()
        declarations = '\n'.join(extract(packets, sig)+';' for sig in
            ['enum class DmaDataDst', 'enum class DmaDataSrc', 'struct PM4DmaData'])
        code = PRELUDE+'#include <bit>\n'+PACKETS+r'''
using PM4Type3Header=u32; using VAddr=u64;
template<unsigned S,unsigned N,class T> using BitField=Field<S,N,T>;
bool enabled=false;
bool ExecutorInertRegisterDmaEnabled(){return enabled;}
bool ExecutorGpuOnlyGdsFillPacket(const PM4Header*,size_t){return false;}
bool ExecutorGpuGdsDmaPacket(const PM4Header*,size_t){return false;}
bool ExecutorDeferredOcclusionQueryDumpEnabled(){return false;}
'''+declarations
        for sig in ['static bool ExecutorInertRegisterDmaPacket(',
                    'static bool ExecutorPm4UsesHostMemory(',
                    'void Liverpool::OrderGpuWorkAfterCompletionForExecutor(',
                    'void Liverpool::SynchronizePm4HostAccessForExecutor(']:
            code += extract(source, sig)
        code += r'''
int main(){
 std::array<u32,7> good{0xc0055000,0x60000000,0x5b500900,2,0x3022c,0,0x282002e4};
 auto check=[&](auto words,size_t count=7){auto p=std::bit_cast<PM4DmaData>(words);
  return ExecutorInertRegisterDmaPacket(reinterpret_cast<PM4Header*>(&p),count);};
 require(!check(good),"default must retain wait"); enabled=true;
 require(check(good),"captured register packet not admitted");
 require(!ExecutorInertRegisterDmaPacket(nullptr,7),"null packet");
 for(size_t count:{0,1,6,8})require(!check(good,count),"short/long packet");
 // Every control/header/destination bit and every command flag is closed.
 for(size_t word:{0,1,4,5})for(unsigned bit=0;bit<32;++bit){
  auto bad=good;bad[word]^=1u<<bit;require(!check(bad),"unknown packet admitted");}
 for(unsigned bit=21;bit<32;++bit){auto bad=good;bad[6]^=1u<<bit;
  require(!check(bad),"CP/RAW_WAIT/address-space flag escaped");}
 for(auto bytes:{0u,1u,3u,5u}){auto bad=good;bad[6]=0x28200000|bytes;
  require(!check(bad),"invalid byte span");}
 auto bad=good;bad[3]=256;require(!check(bad),"non40bit source");
 bad=good;bad[2]|=1;require(!check(bad),"unaligned source");
 bad=good;bad[2]=bad[3]=0;require(!check(bad),"null source");
 for(u32 bytes:{4u,84u,628u,2164u,0x1ffffcu}){auto p=good;p[6]=0x28200000|bytes;
  require(check(p),"valid register count");}
 for(u32 q:{0u,1u,56u}){
  Liverpool p;int label=0;p.pending[5].push_back([&]{label=1;});
  p.OrderGpuWorkAfterCompletionForExecutor(5,q);
  auto packet=std::bit_cast<PM4DmaData>(good);
  auto* h=reinterpret_cast<PM4Header*>(&packet);
  for(int i=0;i<100;++i)if(ExecutorPm4UsesHostMemory(PM4ItOpcode::DmaData,h,7,q!=0))
   p.SynchronizePm4HostAccessForExecutor(q);
  require(p.flushes==0&&label==0&&p.executor_pm4_host_completion_ticks[q]==5,
          "no-op consumed dependency or published label early");
  if(ExecutorPm4UsesHostMemory(PM4ItOpcode::WriteData,nullptr,0,q!=0))
   p.SynchronizePm4HostAccessForExecutor(q);
  require(label==1&&p.r.scheduler.waits==std::vector<u64>{5},"real store overtook label");
  require(p.executor_pm4_host_completion_ticks[q]==0,"dependency not consumed");
  label=0;p.FlushGpuCompletionBatchForExecutor(true,true);p.r.scheduler.WaitRetirement(5);
  require(label==0,"late completion overwrote host reset");
 }
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-inert-dma-') as folder:
            folder=Path(folder);cpp=folder/'test.cpp';exe=folder/'test.exe';cpp.write_text(code)
            compiler,env,msvc=compiler_command()
            args=compiler+([str(cpp),'/Fe:'+str(exe),'/Fo:'+str(folder/'test.obj')] if msvc
                           else [str(cpp),'-o',str(exe)])
            run=subprocess.run(args,cwd=folder,env=env,capture_output=True,text=True)
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)
            run=subprocess.run([str(exe)],capture_output=True,text=True,timeout=10)
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)

    def test_diagnostics_and_ps5_keep_conservative_route(self):
        source=(ROOT/'funnel-arm/src/video_core/amdgpu/liverpool.cpp').read_text()
        guard=extract(source,'static bool ExecutorInertRegisterDmaEnabled(')
        self.assertIn('#if !defined(LSX4_PS5_DESKTOP_PATH)',guard)
        self.assertIn('TitleScopedOptimizationMarkerEnabled(',guard)
        self.assertIn('!ExecutorEnvFlag("EXECUTOR_ENABLE_LIVE_DMA_CPU_MIRROR")',guard)
        self.assertIn('!ExecutorLiveGnmChecks()',guard)
        self.assertIn('#else\n    return false;',guard)
        self.assertEqual(source.count('if (dma_data->dst_addr_lo == 0x3022C || !rasterizer)'),2)

if __name__=='__main__':unittest.main()
