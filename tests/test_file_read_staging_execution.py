"""Execute the production bounded host-read path, including EOF/error tails."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
HARNESS = r'''
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <vector>
#include "core/libraries/kernel/file_read_staging.h"
using Libraries::Kernel::Detail::ReadViaHostStaging;
void require(bool v) { if (!v) throw std::runtime_error("staging contract"); }
int main() {
  for (std::size_t requested : {0u, 1u, 15u, 16u, 17u, 31u, 32u, 33u, 257u}) {
    for (std::size_t available : {0u, 1u, 15u, 16u, 17u, 32u, 128u, 300u}) {
      std::array<std::byte, 16> scratch;
      scratch.fill(std::byte{0xee});
      std::vector<unsigned char> source(available), destination(requested + 8, 0xcd);
      for (std::size_t i=0; i<available; ++i) source[i]=(i*71+19)%256;
      std::size_t consumed=0, published=0, calls=0;
      const auto result=ReadViaHostStaging(scratch, requested,
        [&](void* p, std::size_t n) {
          require(p==scratch.data() && n<=16 && n>0 && consumed==published);
          ++calls;
          const auto count=std::min(n, available-consumed);
          if (count) std::memcpy(p,source.data()+consumed,count);
          consumed+=count;
          return count;
        }, [&](std::uint64_t offset,const void* p,std::size_t n) {
          require(offset==published && p==scratch.data() && n>0 && n<=16);
          std::memcpy(destination.data()+offset,p,n); published+=n;
        });
      require(result==std::min(requested,available) && result==published);
      require(requested!=0 || calls==0);
      for (std::size_t i=0;i<result;++i) require(destination[i]==source[i]);
      for (std::size_t i=result;i<destination.size();++i) require(destination[i]==0xcd);
    }
  }
  // A short read in the middle of a request must not be retried; no stale tail.
  std::array<std::byte,16> scratch;
  int calls=0; std::uint64_t published=0;
  auto n=ReadViaHostStaging(scratch,100,[&](void*,std::size_t size) {
    ++calls; require(calls<=2); return calls==1?size:std::size_t{3};
  },[&](std::uint64_t offset,const void*,std::size_t size) {
    require(offset==published); published+=size;
  });
  require(n==19 && published==19 && calls==2);
  // An initial error publishes nothing (fread exposes its error flag separately).
  calls=0;
  n=ReadViaHostStaging(scratch,UINT64_MAX,[&](void*,std::size_t size) {
    require(size==16); ++calls; return std::size_t{0};
  },[](std::uint64_t,const void*,std::size_t) { require(false); });
  require(n==0 && calls==1);
  std::cout << "74 bounded read/EOF/error cases passed\n";
}
'''

class FileReadStagingExecution(unittest.TestCase):
    def test_runtime_contract(self):
        command, environment, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-file-read-') as directory:
            root = Path(directory)
            source = root / 'probe.cpp'
            source.write_text(HARNESS)
            exe = root / ('probe.exe' if os.name == 'nt' else 'probe')
            if msvc:
                args = ['/I' + str(ROOT / 'funnel-arm/src'), str(source), '/Fe:' + str(exe)]
            else:
                args = ['-I', str(ROOT / 'funnel-arm/src'), str(source), '-o', str(exe)]
            subprocess.run(command + args, cwd=root, env=environment, check=True,
                           capture_output=True, timeout=90)
            run = subprocess.run([str(exe)], check=True, capture_output=True, text=True, timeout=10)
            self.assertIn('74 bounded', run.stdout)

    def test_production_publication_order(self):
        text = (ROOT / 'funnel-arm/src/core/libraries/kernel/file_system.cpp').read_text()
        text = text.split('s64 ReadFile(',1)[1].split('s64 PS4_SYSV_ABI readv',1)[0]
        self.assertIn('thread_local std::array<std::byte, 64 * 1024>',text)
        self.assertNotIn('ReadRaw<u8>(buf',text)
        self.assertLess(text.index('InvalidateMemory(destination'),text.index('std::memcpy'))
        self.assertLess(text.index('std::memcpy'),text.index('MarkGuestDirtyRange'))
        self.assertIn('errno = read_errno;',text)

if __name__ == '__main__':
    unittest.main()
