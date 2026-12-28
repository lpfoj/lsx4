"""Read-only late wait diagnostics survive exhausted startup budgets, default OFF."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class LateWaitProbe(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def run_probe(self, enabled):
        body = (ROOT / 'src/executor/ps5_desktop/wait_probe.inl').read_text(encoding='utf-8')
        self.execute(r'''
#include <atomic>
#include <array>
#include <cassert>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>
#define __ANDROID__ 1
constexpr int F_OK=0,SYS_gettid=1;
''' + f'constexpr bool marker_enabled={str(enabled).lower()};\n' + r'''
int checks=0,reads=0;
std::vector<std::string> records;
int access(const char* p,int m){++checks;assert(m==F_OK);
 assert(std::string(p).ends_with("diag-ps5-waits"));return marker_enabled?0:-1;}
long syscall(int n){assert(n==SYS_gettid);return 42;}
bool TryReadGuestBytes(uint64_t a,void* p,size_t n){++reads;assert(a==0x4000&&n==8);
 uint64_t caller=0x920000123;std::memcpy(p,&caller,n);return true;}
namespace Lsx4::Translation {struct HleBridgeRequest {
 uint64_t guest_stack=0x4000;std::array<uint64_t,6> integer_arguments{0x100,0x200,0,0,0,0};};}
FILE* probe_open(const char*,const char*){return reinterpret_cast<FILE*>(1);}
int probe_close(FILE*){return 0;}
int probe_print(FILE*,const char* f,...){char line[1024];va_list a;va_start(a,f);
 std::vsnprintf(line,sizeof(line),f,a);va_end(a);records.emplace_back(line);return 0;}
namespace std {using ::probe_open;using ::probe_close;using ::probe_print;}
#define fopen probe_open
#define fclose probe_close
#define fprintf probe_print
''' + body + r'''
int main(){
 Lsx4::Translation::HleBridgeRequest r;uint64_t result=0xface;
 for(unsigned i=0;i<200;++i){
  Ps5WaitProbe probe{"WKAXJ4XBPQ4",r,result};
  auto before=records.size();
  for(unsigned p=0;p<99;++p)probe.StillBlocked(4,0);
  assert(records.size()==before);
  probe.StillBlocked(4,1);assert(records.size()==before);
  probe.StillBlocked(4,0);
  if(marker_enabled&&i<128){assert(records.size()==before+1);
   assert(records.back().find("stage=blocked")!=std::string::npos);
   assert(records.back().find("waiting=4 pending=0")!=std::string::npos);
   assert(records.back().find("caller=920000123")!=std::string::npos);}
  else assert(records.size()==before);
  for(unsigned p=0;p<1000;++p)probe.StillBlocked(4,0);
  assert(result==0xface&&r.guest_stack==0x4000&&r.integer_arguments[0]==0x100);
 }
 assert(checks==1);
 if(marker_enabled)assert(records.size()==64*2+128&&reads==200);
 else assert(records.empty()&&reads==0);
}
''')

    def test_default_off_has_no_reads_or_output(self):
        self.run_probe(False)

    def test_late_blocked_records_have_separate_bounded_budget(self):
        self.run_probe(True)


if __name__ == '__main__':
    unittest.main()
