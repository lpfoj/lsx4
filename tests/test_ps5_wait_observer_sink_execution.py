"""Execute the actual bounded private observer sink with deterministic IO doubles."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]


class WaitObserverSinkExecution(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def source(self):
        return support.block((ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(),
                             'void WritePs5WaitObservation(')

    def preamble(self, failure):
        return r'''
#include <cassert>
#include <cerrno>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <string>
constexpr int O_WRONLY=1,O_CREAT=2,O_EXCL=4,O_APPEND=8,O_CLOEXEC=16,O_NOFOLLOW=32;
unsigned opens{},writes{};std::string path,text;int flags{},mode{};
int getpid(){return 7123;}
int open(const char*p,int f,int m){++opens;path=p;flags=f;mode=m;errno=EACCES;return '''+str(-1 if failure else 19)+r''';}
long long write(int f,const void*p,std::size_t n){assert(f==19);++writes;text.append(static_cast<const char*>(p),n);errno=EIO;return -1;}
'''

    def test_exclusive_private_append_bounded_errno_and_one_process_file(self):
        self.execute(self.preamble(False) + self.source() + r'''
int main(){errno=EDOM;WritePs5WaitObservation("x",0);WritePs5WaitObservation("x",-1);
 WritePs5WaitObservation("x",768);assert(!opens&&!writes&&errno==EDOM);
 WritePs5WaitObservation("first\n",6);assert(opens==1&&writes==1&&errno==EDOM);
 assert(path.starts_with("/data/user/0/app.lsx4.android/files/lsx4-home/diag-ps5-wait-exit-7123-"));
 assert(path.ends_with(".txt")&&flags==63&&mode==0600&&text=="first\n");
 errno=ERANGE;WritePs5WaitObservation("last\n",5);
 assert(opens==1&&writes==2&&errno==ERANGE&&text=="first\nlast\n");
}
''')

    def test_failed_creation_never_retries_or_truncates_and_preserves_errno(self):
        self.execute(self.preamble(True) + self.source() + r'''
int main(){errno=EDOM;for(unsigned i=0;i<1024;++i)WritePs5WaitObservation("record\n",7);
 assert(opens==1&&!writes&&errno==EDOM&&text.empty());}
''')


if __name__ == '__main__':
    unittest.main()
