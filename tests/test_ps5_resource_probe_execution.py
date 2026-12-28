"""Execute the production diagnostic, including OFF and bounded ON routes."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class ResourceProbe(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def run_probe(self, enabled):
        body = (ROOT / 'src/executor/ps5_desktop/resource_probe.inl').read_text(encoding='utf-8')
        header = (ROOT / 'src/executor/ps5_desktop/gen5_compute_recompiler.h').as_posix()
        self.execute(r'''
#include <algorithm>
#include <atomic>
#include <cassert>
#include <cstdarg>
#include <cstdio>
#include <string>
#include <vector>
''' + '#include "' + header + '"\n' + r'''
#define __ANDROID__ 1
constexpr int F_OK=0,ANDROID_LOG_INFO=4;
unsigned checks=0;
std::vector<std::string> messages;
''' + f'constexpr bool marker_enabled={str(enabled).lower()};\n' + r'''
int access(const char* path,int mode){
 ++checks;assert(mode==F_OK);
 assert(std::string(path)=="/data/user/0/app.lsx4.android/files/lsx4-home/diag-ps5-resource-capture");
 return marker_enabled?0:-1;
}
int __android_log_print(int,const char* tag,const char* format,...){
 assert(std::string(tag)=="LSX4-PS5-RESOURCE");
 char text[1024];va_list args;va_start(args,format);
 std::vsnprintf(text,sizeof(text),format,args);va_end(args);
 messages.emplace_back(text);return 0;
}
''' + body + r'''
int main(){
 Lsx4::Ps5Desktop::Gen5ComputeProgramInfo info;
 info.buffers.resize(70);
 for(auto& b:info.buffers){b.guest_address=0x123456789;b.byte_count=0x98765;
  b.descriptor={1,2,3,4,5,6,7,8};b.descriptor_dword_count=8;b.user_data_dword=16;
  b.read=true;b.written=true;b.atomic=true;}
 for(int i=0;i<40;++i) CaptureFailedGen5Resources(0x5006ea100,info,"compute-buffers");
 assert(checks==1);
 for(const auto& b:info.buffers){assert(b.guest_address==0x123456789&&b.byte_count==0x98765);
  assert(b.descriptor[0]==1&&b.descriptor[7]==8&&b.read&&b.written&&b.atomic);}
 if(!marker_enabled){assert(messages.empty());return 0;}
 assert(messages.size()==32*65); // one header + at most64 buffers per failure
 assert(messages[0].find("buffers=70")!=std::string::npos);
 assert(messages[1].find("addr=0x123456789 bytes=0x98765 ud=16 words=8 rw=1/1/1")!=std::string::npos);
 assert(messages[64].find("i=63 ")!=std::string::npos);
 assert(messages[65].find("failed capture=1 ")!=std::string::npos);
}
''')

    def test_default_off_no_output_or_mutation(self):
        self.run_probe(False)

    def test_enabled_has_bounded_resource_detail_without_mutation(self):
        self.run_probe(True)


if __name__ == '__main__':
    unittest.main()
