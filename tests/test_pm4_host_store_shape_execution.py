"""Run production bounded diagnostic on real packet words; no guest backing reads."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_pm4_host_completion_order_execution import PRELUDE, extract, compiler_command
from tests.test_pm4_event_host_order_execution import PACKETS

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'funnel-arm/src/video_core/amdgpu/liverpool.cpp'

class HostStoreShape(unittest.TestCase):
    def test_bounded_metadata_and_no_guest_access(self):
        source=SOURCE.read_text()
        driver=(ROOT/'funnel-arm/src/core/libraries/videoout/driver.h').read_text()
        logger=r'''
std::vector<std::string> lines;
template<typename... T> void __android_log_print(int,const char*,const char* fmt,T... args){
 char b[1024];std::snprintf(b,sizeof(b),fmt,args...);lines.emplace_back(b);
}
'''
        code='#define __ANDROID__ 1\n#include <cstdio>\n'+PRELUDE.replace(
            'template<typename...T> void __android_log_print(T...){}',logger)+PACKETS
        code+='namespace Libraries::VideoOut {struct VideoOutPort {std::array<u64,16> buffer_labels{};'
        code+=extract(driver,'static uintptr_t CanonicalLabelAddress(')
        code+=extract(driver,'bool IsVoLabel(')+'};}\n'
        code+='bool diagnostic=false; bool ExecutorPm4HostWaitDiagnosticEnabled(){return diagnostic;}\n'
        code+=extract(source,'static void ExecutorRecordPm4HostStoreShape(')
        code+=r'''
int main(){
 Libraries::VideoOut::VideoOutPort port;
 std::array<u32,5> words{0,5u<<8,0xdeadbeef,0x1234,42};
 auto before=words;
 auto* h=reinterpret_cast<const PM4Header*>(words.data());
 ExecutorRecordPm4HostStoreShape(PM4ItOpcode::WriteData,nullptr,5,false,&port);
 ExecutorRecordPm4HostStoreShape(PM4ItOpcode::WriteData,h,5,false,&port);
 require(lines.empty(),"disabled diagnostic not inert");diagnostic=true;
 for(size_t n:{0u,1u,2u,3u,0x4002u})
  ExecutorRecordPm4HostStoreShape(PM4ItOpcode::WriteData,h,n,false,&port);
 ExecutorRecordPm4HostStoreShape(PM4ItOpcode::DmaData,h,5,false,&port);
 require(lines.empty(),"invalid packet read/logged");
 for(int i=0;i<128;++i) ExecutorRecordPm4HostStoreShape(PM4ItOpcode::WriteData,h,5,false,&port);
 require(words==before,"packet mutated");require(lines.size()==5,"unbounded logging");
 require(lines.back().find("calls=128")!=std::string::npos,"bad count");
 require(lines.back().find("minBytes=4 maxBytes=4")!=std::string::npos,"bad size");
 require(lines.back().find("firstData=0x0000002a")!=std::string::npos,"wrong payload metadata");
 require(lines.back().find("voLabel=0")!=std::string::npos,"unowned address labeled VO");
 // Only packet metadata is read: the invalid guest destination above must never be dereferenced.
 auto alias=reinterpret_cast<uintptr_t>(port.buffer_labels.data())|0xab00000000000000ull;
 words[2]=static_cast<u32>(alias);words[3]=static_cast<u32>(alias>>32);
 ExecutorRecordPm4HostStoreShape(PM4ItOpcode::WriteData,h,4,true,&port);
 require(lines.back().find("voLabel=1")!=std::string::npos,"tagged VO alias missed");
 require(lines.back().find("minBytes=0 maxBytes=0")!=std::string::npos,"empty payload read");
 words[1]=(1u<<8)|57;
 auto count=lines.size();
 ExecutorRecordPm4HostStoreShape(PM4ItOpcode::EventWrite,h,5,false,&port);
 ExecutorRecordPm4HostStoreShape(PM4ItOpcode::EventWrite,h,4,true,&port);
 require(lines.size()==count,"non-graphics/malformed query logged");
 ExecutorRecordPm4HostStoreShape(PM4ItOpcode::EventWrite,h,4,false,&port);
 require(lines.back().find("kind=query")!=std::string::npos,"query not identified");
 require(lines.back().find("firstData=0x00000000")!=std::string::npos,"query payload read");
 // Exercise all WriteData buckets (including unknown destination selectors) safely.
 for(bool compute:{false,true})for(bool vo:{false,true})for(u32 one:{0u,1u})for(u32 dst=0;dst<16;++dst){
  words[1]=(dst<<8)|(one<<16);auto address=vo?alias:0x1234deadbeefull;
  words[2]=static_cast<u32>(address);words[3]=static_cast<u32>(address>>32);
  ExecutorRecordPm4HostStoreShape(PM4ItOpcode::WriteData,h,5,compute,&port);
 }
 for(auto value:port.buffer_labels) require(value==0,"guest/VO backing changed");
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-host-store-') as folder:
            folder=Path(folder);cpp=folder/'test.cpp';exe=folder/'test.exe';cpp.write_text(code)
            compiler,env,msvc=compiler_command()
            args=compiler+([str(cpp),'/Fe:'+str(exe),'/Fo:'+str(folder/'test.obj')] if msvc else [str(cpp),'-o',str(exe)])
            result=subprocess.run(args,cwd=folder,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            result=subprocess.run([str(exe)],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_shape_is_recorded_only_after_existing_host_wait(self):
        source=SOURCE.read_text()
        for q,n,c in [('0','packet_words','false'),('vqid + 1','packet_total_words','true')]:
            sequence=(f'SynchronizePm4HostPacketForExecutor({q}, opcode);',
                      f'ExecutorRecordPm4HostDmaShape(opcode, header, {n}, {c});',
                      f'ExecutorRecordPm4HostStoreShape(opcode, header, {n}, {c}, vo_port);')
            start=source.index(sequence[0]);end=source.index(sequence[2],start)
            self.assertIn(sequence[1],source[start:end])
