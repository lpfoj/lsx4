"""Execute native marker publication and compare bytes with the legacy builder."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_pm4_host_completion_order_execution import extract
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'funnel-arm/src/core/libraries/gnmdriver/gnmdriver.cpp'


class GnmMarkerWrite(unittest.TestCase):
    def test_exact_bytes_write_admission_and_release(self):
        source = SOURCE.read_text()
        scope = extract(source, 'class GnmCommandWriteScope') + ';'
        push = extract(source, 's32 PS4_SYSV_ABI sceGnmInsertPushMarker(')
        names = ['sceGnmDispatchInitDefaultHardwareState'] + [
            'sceGnmDrawInitDefaultHardwareState'+suffix for suffix in ('','175','200','350')]
        init = '\n'.join(extract(source, 'u32 PS4_SYSV_ABI '+name+'(') for name in names)
        legacy_init = init
        for name in sorted(names, key=len, reverse=True):

            import re
            legacy_init = re.sub(r'\b'+name+r'\b', 'Legacy'+name, legacy_init)
        setup = extract(source, 'static inline u32* ClearContextState(')
        trailing = extract(source, 'static inline u32* WriteTrailingNop(u32* cmdbuf, u32 data_block_size)')
        code = r'''
#include <array>
#include <cstdint>
#include <cstring>
#include <cstdio>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>
#include <utility>
using u8=uint8_t;using u32=uint32_t;using u64=uint64_t;using VAddr=uint64_t;using s32=int32_t;
#define CHECK(x) do{if(!(x))throw std::runtime_error(#x);}while(0)
#define PS4_SYSV_ABI
#define LOG_TRACE(...)
constexpr int ORBIS_OK=0;
bool ExecutorLiveTelemetryEnabled(){return false;}
void ExecutorLiveGnmBuilderLog(const char*,const char*,u32*,u32,const char* =nullptr){}
enum class PM4ItOpcode {Nop=16,AcquireMem=88,SetShReg=118};enum class PM4ShaderType {ShaderGraphics=0,ShaderCompute=1};
struct PM4Type3Header {u32 value;PM4Type3Header(PM4ItOpcode op,u32 n,PM4ShaderType s=PM4ShaderType::ShaderGraphics):value(0xc0000000|(u32(op)<<8)|(n<<16)|(u32(s)<<1)){} };
struct PM4CmdNop {PM4Type3Header header;u32 data_block[1024];struct PayloadType{static constexpr u32 DebugMarkerPush=0x68750001;};};
template<PM4ItOpcode op>u32* WriteHeader(u32*b,u32 n,PM4ShaderType s=PM4ShaderType::ShaderGraphics){PM4Type3Header h(op,n-1,s);std::memcpy(b,&h,4);return b+1;}
template<typename...Args>u32* WriteBody(u32*b,Args...v){std::array<u32,sizeof...(Args)> a{v...};std::memcpy(b,a.data(),sizeof(a));return b+a.size();}
struct PM4CmdSetData{template<PM4ShaderType s>static u32* SetShReg(u32*b,u32 reg,u32 v){return WriteBody(WriteHeader<PM4ItOpcode::SetShReg>(b,2,s),reg,v);}};
bool neo=false;bool UseNeoCompatSequences=false;bool sceKernelIsNeoMode(){return neo;}
int pins=0;bool allow=true;std::vector<int> events;u64 admitted_bytes=0;
namespace Core {
struct MemoryManager {
 struct SnapshotReadGuard {
  bool owns=true;SnapshotReadGuard(){++pins;}
  SnapshotReadGuard(SnapshotReadGuard&&o):owns(std::exchange(o.owns,false)){}
  ~SnapshotReadGuard(){if(owns)--pins;}
 };
 SnapshotReadGuard AcquireSnapshotReadGuard(){return {};}
 bool ValidateSnapshotAccess(const SnapshotReadGuard&,VAddr a,u64 n,bool r,bool w){
  CHECK(pins==1 && !r && w);admitted_bytes=n;return allow && a && n;
 }
};
struct Memory {static MemoryManager* Instance(){static MemoryManager m;return &m;}};
}
namespace VideoCore {
struct BulkGuestWriteThreadState{};
struct PageManager {
 static void PrepareBulkGuestWrite(VAddr,u64){CHECK(pins==1);events.push_back(1);}
 static void EnterBulkGuestWrite(VAddr,u64){CHECK(pins==1);events.push_back(2);}
 static void LeaveBulkGuestWrite(VAddr,u64){CHECK(pins==1);events.push_back(4);}
};
BulkGuestWriteThreadState* ResolveBulkGuestWriteThreadState(){static BulkGuestWriteThreadState s;return &s;}
void BeginBulkGuestWrite(BulkGuestWriteThreadState*,VAddr,u64){events.push_back(3);}
void EndBulkGuestWrite(BulkGuestWriteThreadState*){CHECK(pins==1);events.push_back(5);}
}
#define __ANDROID__ 1
''' + '#include "' + (ROOT/'funnel-arm/src/core/libraries/gnmdriver/gnmdriver_init.h').as_posix() + '"\nusing namespace Libraries::GnmDriver;\n' + scope + '\n' + setup + '\n' + trailing + '\n' + push + '\n' + init + '\n#undef __ANDROID__\n' + push.replace(
            'sceGnmInsertPushMarker', 'LegacyPushMarker') + '\n' + legacy_init + r'''
int main(){
 for(unsigned len=0;len<128;++len){
  std::string marker(len,'m');
  u32 size=((len+8)>>2)+((len+12)>>3)*2+2;
  std::array<u32,256> expected,actual;
  expected.fill(0xdeadbeef);actual=expected;events.clear();
  CHECK(LegacyPushMarker(expected.data(),size,marker.c_str())==0);
  CHECK(sceGnmInsertPushMarker(actual.data(),size,marker.c_str())==0);
  CHECK(actual==expected && pins==0);
  CHECK((events==std::vector<int>{1,2,3,4,5}));
  // Guest-readonly/unowned ranges are refused without any packet mutation.
  allow=false;events.clear();actual.fill(0xdeadbeef);expected=actual;
  CHECK(sceGnmInsertPushMarker(actual.data(),size,marker.c_str())==-1);
  CHECK(actual==expected && events.empty() && pins==0);allow=true;
  CHECK(sceGnmInsertPushMarker(actual.data(),size+1,marker.c_str())==-1);
  CHECK(actual==expected && events.empty() && pins==0);
 }
 using Init=u32(*)(u32*,u32);
 const std::array<std::pair<Init,Init>,5> inits{{INIT_PAIRS}};
 for (bool n : {false,true}) for (bool compat : {false,true}) {
  neo=n;UseNeoCompatSequences=compat;
  for(auto [current,legacy] : inits) {
   for (u32 capacity : {255u,256u,512u,0x80000u}) {
    std::array<u32,258> actual,expected;
    actual.fill(0xdeadbeef);expected=actual;events.clear();
    const auto result=current(actual.data()+1,capacity);
    CHECK(result==legacy(expected.data()+1,capacity));
    CHECK(actual==expected && actual.front()==0xdeadbeef && actual.back()==0xdeadbeef);
    CHECK(pins==0);
    if(capacity<256) CHECK(events.empty());
    else {CHECK(admitted_bytes==1024);CHECK((events==std::vector<int>{1,2,3,4,5}));}
   }
   allow=false;events.clear();std::array<u32,256> target;target.fill(0xdeadbeef);
   CHECK(current(target.data(),256)==0 && events.empty() && pins==0);
   for(auto word:target) CHECK(word==0xdeadbeef);
   allow=true;
  }
 }
 // RAII releases the writer even when the body fails.
 events.clear();u32 target[8]{};
 try{GnmCommandWriteScope scope(target,8);CHECK(bool(scope));throw 1;}catch(int){}
 CHECK((events==std::vector<int>{1,2,3,4,5}) && pins==0);
}
'''.replace('INIT_PAIRS', ','.join('{'+name+',Legacy'+name+'}' for name in names))
        with tempfile.TemporaryDirectory(prefix='lsx4-gnm-write-') as tmp:
            path=Path(tmp);src=path/'test.cpp';exe=path/('test.exe' if os.name=='nt' else 'test')
            src.write_text(code)
            cmd,env,msvc=compiler_command()
            args=([str(src),'/Fe:'+str(exe),'/Fo:'+str(path/'test.obj')] if msvc
                  else [str(src),'-o',str(exe)])
            result=subprocess.run(cmd+args,cwd=path,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            result=subprocess.run([str(exe)],capture_output=True,text=True,timeout=15)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_marker_family_uses_ps4_only_scope_before_writes(self):
        source=SOURCE.read_text()
        for name in ('DingDong','Pop','PushColor','Push','Set'):
            body=extract(source,'s32 PS4_SYSV_ABI sceGnmInsert'+name+'Marker(')
            scope=body.index('GnmCommandWriteScope write{cmdbuf, size};')
            self.assertIn('!defined(LSX4_PS5_DESKTOP_PATH)',body[:scope])
            first_write=body.index('WritePacket<') if name in ('DingDong','Pop') else body.index('nop->header =')
            self.assertLess(scope,first_write)
            self.assertIn('if (!write) return -1;',body)

    def test_init_family_pins_packet_span_not_caller_capacity(self):
        source=SOURCE.read_text()
        names=['sceGnmDispatchInitDefaultHardwareState']+[
            'sceGnmDrawInitDefaultHardwareState'+suffix for suffix in ('','175','200','350')]
        for name in names:
            body=extract(source,'u32 PS4_SYSV_ABI '+name+'(')
            scope=body.index('GnmCommandWriteScope write{cmdbuf, HwInitPacketSize};')
            self.assertIn('!defined(LSX4_PS5_DESKTOP_PATH)',body[:scope])
            self.assertLess(body.index('if (size < HwInitPacketSize)'),scope)
            self.assertIn('if (!write) return 0;',body)
            first_write=body.index('PM4CmdSetData::SetShReg<') if name.startswith('sceGnmDispatch') else body.index('ClearContextState(')
            self.assertLess(scope,first_write)


if __name__=='__main__':unittest.main()
