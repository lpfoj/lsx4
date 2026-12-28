"""Execute the real persistent transform pool's opt-in reserved partitions."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class ReservedTransformShares(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_parallel_native_transforms_match_full_serial_bytes(self):
        pool = (ROOT/'src/executor/ps5_desktop/ps5_parallel_work.h').read_text()
        role = (ROOT/'src/executor/ps5_desktop/scoped_transform_worker_role.h').as_posix()
        pool = pool.replace('#include <unistd.h>', '#include <string_view>\n'
            '#define F_OK 0\nint access(const char* p,int){return '
            'std::string_view(p).ends_with("diag-ps5-transform-reserved-shares") ? 0 : -1;}\n')
        pool = pool.replace('"executor/ps5_desktop/scoped_transform_worker_role.h"', '"'+role+'"')
        source = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        pattern = execution.block(source, 'bool GetGen5SwizzlePattern(')
        transform = execution.block(source, 'bool TransformGen5GuestImage(')
        agc = (ROOT/'src/executor/ps5_desktop/agc_video_scanout.h').as_posix()
        self.execute('#include "'+agc+'"\n#include <cassert>\n'+pool+
            '\nusing namespace Lsx4::Ps5Desktop;\n'
            'inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}\n'
            'inline int __builtin_popcount(unsigned v){return std::popcount(v);}\n'+pattern+
            '\n#define LSX4_PS5_SPLIT_ROWS(n,g,b) Ps5ParallelWork::Instance().For(n,4,g,b)\n'+
            transform+'\n#undef LSX4_PS5_SPLIT_ROWS\n'+
            transform.replace('TransformGen5GuestImage(', 'SerialTransform(')+r'''
int main() {
 for(unsigned mode:{24u,27u})for(unsigned bytes:{1u,4u,8u,16u})
 for(unsigned slice:{0u,7u})for(bool to:{true,false}) {
  const unsigned w=1025,h=259;const size_t linear=size_t(w)*h*bytes;
  std::array<uint32_t,16> xm{},ym{};unsigned bits{},block{};
  assert(GetGen5SwizzlePattern(mode,bytes,xm,ym,bits,block,true));
  const unsigned n=std::countr_zero(block/bytes),bw=1u<<((n+1)/2),bh=1u<<(n/2);
  const size_t guest=size_t((w+bw-1)/bw)*((h+bh-1)/bh)*block;
  const auto in=to?guest:linear,out=to?linear:guest;
  std::vector<uint8_t> src(in+17),a(out+17,0xc7),b=a;
  uint32_t state=0x137;for(auto& v:src){state=state*1664525+1013904223;v=state>>24;}
  const auto input=std::span<const uint8_t>(src).subspan(3,in);
  auto actual=std::span<uint8_t>(a).subspan(5,out),oracle=std::span<uint8_t>(b).subspan(5,out);
  assert(TransformGen5GuestImage(to,input,actual,mode,w,h,bytes,true,slice,!to,false));
  assert(SerialTransform(to,input,oracle,mode,w,h,bytes,true,slice,!to,false));
  assert(a==b); // every byte including dirty padded blocks and unaligned canaries
 }
}
''')

    def test_every_partition_completes_once_and_concurrent_callers_stay_serial(self):
        source = (ROOT/'src/executor/ps5_desktop/ps5_parallel_work.h').read_text()
        role = (ROOT/'src/executor/ps5_desktop/scoped_transform_worker_role.h').as_posix()


        source = source.replace('#include <unistd.h>', '#include <string_view>\n'
            '#define F_OK 0\n'
            'std::atomic<bool> test_reserved{true},test_serial{false};\n'
            'int access(const char* p,int){std::string_view s(p);return '
            '(s.ends_with("diag-ps5-transform-reserved-shares") ? '
            'test_reserved.load() : test_serial.load()) ? 0 : -1;}\n')
        source = source.replace('"executor/ps5_desktop/scoped_transform_worker_role.h"',
                                '"'+role+'"')
        self.execute('#include <cassert>\n#include <array>\n#include <future>\n'
            '#include <set>\n'+source+r'''
int main() {
 using Lsx4::Ps5Desktop::Ps5ParallelWork;
 auto& pool=Ps5ParallelWork::Instance();
 const auto main_id=std::this_thread::get_id();
 for(unsigned job=0;job<400;++job) {
  const unsigned count=job%19+1,granule=job%5+1;
  std::vector<unsigned> visits(count);std::set<std::thread::id> ids;
  std::mutex output;
  pool.For(count,4,granule,[&](unsigned first,unsigned last) {
   assert(first<last&&last<=count&&first%granule==0);
   assert(last==count||last%granule==0);
   std::lock_guard lock{output};ids.insert(std::this_thread::get_id());
   for(auto i=first;i<last;++i)++visits[i];
  });
  for(auto n:visits)assert(n==1);
  assert(ids.contains(main_id));
  assert(ids.size()==std::min(4u,(count+granule-1)/granule));
 }
 // A second caller cannot overwrite a live job. It executes its complete
 // body serially while the first submitter's helpers own the joined shares.
 std::atomic<bool> entered=false,release=false;std::atomic<unsigned> sum=0;
 auto first=std::async(std::launch::async,[&] {
  pool.For(41,4,3,[&](unsigned begin,unsigned end) {
   entered=true;while(!release.load())std::this_thread::yield();sum+=end-begin;
  });
 });
 while(!entered.load())std::this_thread::yield();
 unsigned fallback=0;
 pool.For(37,4,1,[&](unsigned begin,unsigned end) {
  assert(std::this_thread::get_id()==main_id);assert(begin==0&&end==37);++fallback;
 });
 assert(fallback==1);release=true;first.get();assert(sum==41);
 // Switch the diagnostic off: the old work-stealing route still publishes
 // each byte once and waits for all claimed shares, including rapid reuse.
 test_reserved=false;std::this_thread::sleep_for(std::chrono::milliseconds(2100));
 for(unsigned job=0;job<100;++job) {
  std::array<unsigned,43> visits{};std::mutex output;
  pool.For(43,4,2,[&](unsigned begin,unsigned end) {
   std::lock_guard lock{output};for(auto i=begin;i<end;++i)++visits[i];
  });
  for(auto n:visits)assert(n==1);
 }
 test_serial=true;std::this_thread::sleep_for(std::chrono::milliseconds(2100));
 unsigned calls=0;pool.For(41,4,1,[&](unsigned begin,unsigned end) {
  assert(std::this_thread::get_id()==main_id&&begin==0&&end==41);++calls;
 });assert(calls==1);
}
''')

    def test_no_missing_share_can_outlive_the_job_parameters(self):
        source = (ROOT/'src/executor/ps5_desktop/ps5_parallel_work.h').read_text()
        worker = execution.block(source, 'void Worker(')
        self.assertIn('reserved = reserved_shares_', worker)
        self.assertIn('if (reserved && reserved_part >= parts_) continue;', worker)
        self.assertIn('if (reserved) RunPart(reserved_part)', worker)
        self.assertNotIn('if (reserved_shares_)', worker)
        caller = execution.block(source, 'void For(')
        self.assertIn('if (reserved_shares_) RunPart(0u)', caller)
        self.assertIn('done_.wait(lock, [&] { return remaining_ == 0u; });', caller)


if __name__ == '__main__':
    unittest.main()
