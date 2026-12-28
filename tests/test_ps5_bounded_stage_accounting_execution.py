"""Execute the isolated accounting contract; no presenter/runtime/device wiring."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / 'src/executor/ps5_desktop/ps5_bounded_stage_accounting.h'


class BoundedStageAccounting(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def prefix(self):
        return '#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + HEADER.as_posix() + '"\n' + r'''
#include <cassert>
#include <type_traits>
using namespace Lsx4::Ps5Desktop;
using A=Ps5BoundedStageAccounting;using K=Ps5StageKey;using Stamp=Ps5StageStamp;
Stamp S(uint64_t wall,uint64_t cpu=0,uint64_t thread=1,bool valid=true){return {wall,cpu,thread,valid};}
const Ps5StageTotals& T(const A::Snapshot& s,K k){return s.keys[size_t(k)];}
static_assert(!std::is_copy_constructible_v<A::Token>);
static_assert(std::is_nothrow_move_constructible_v<A::Token>);
static_assert(std::is_trivially_copyable_v<A::Snapshot>);
'''

    def test_nested_inclusive_full_late_tail_and_one_shot_deadline(self):
        self.execute(self.prefix() + r'''
int main(){
 A a;assert(!a.Arm(false,100));assert(!a.MayBegin());
 assert(!a.Arm(true,UINT64_MAX-A::WindowNs+1));assert(a.Read().phase==A::Phase::Idle);
 assert(a.Arm(true,100));assert(!a.Arm(true,100));assert(!a.Stop(99));
 auto dcb=a.Begin(K::Dcb,S(100,10));assert(dcb);
 auto draw=a.Begin(K::Graphics,S(110,20),&dcb);assert(draw);
 auto upload=a.Begin(K::DrawSnapshotState,S(120,21),&draw);assert(upload);
 auto now=a.Read();assert(now.admissions==3&&now.open_or_reserving==3&&!now.settled);
 assert(a.End(upload,S(220,41)));assert(!a.End(upload,S(221,42)));
 assert(a.End(draw,S(300,61))); // Inclusive children must not be added to parent.
 const auto deadline=100+A::WindowNs;
 assert(!a.Begin(K::Graphics,S(deadline,70)));assert(!a.MayBegin());
 now=a.Read();assert(now.reason==A::CloseReason::Deadline&&now.open_or_reserving==1&&!now.settled);
 assert(T(now,K::Dcb).open==1&&T(now,K::Dcb).completed==0);
 assert(a.End(dcb,S(deadline+500,75))); // FULL tail, never an8s clipping.
 now=a.Read();assert(now.settled&&now.admissions==3&&now.open_or_reserving==0);
 assert(T(now,K::Dcb).wall_ns==A::WindowNs+500&&T(now,K::Dcb).thread_cpu_ns==65);
 assert(T(now,K::Dcb).late==1&&T(now,K::Dcb).completed==1&&T(now,K::Dcb).closed==1);
 assert(T(now,K::Graphics).wall_ns==190&&T(now,K::DrawSnapshotState).wall_ns==100);
 assert(T(now,K::Graphics).thread_cpu_ns==41&&T(now,K::DrawSnapshotState).thread_cpu_ns==20);
 assert(!a.Arm(true,deadline+1000));assert(!a.Begin(K::Dcb,S(deadline+1000)));
 for(const auto& x:now.keys)assert(x.admitted==x.closed+x.open&&x.closed==x.completed+x.invalid_clock+x.abandoned);
 A explicit_stop;assert(explicit_stop.Arm(true,0));auto tail=explicit_stop.Begin(K::PendingPublication,S(1,4));
 assert(explicit_stop.Stop(20));assert(!explicit_stop.Begin(K::Dcb,S(21)));
 assert(explicit_stop.End(tail,S(100,8)));now=explicit_stop.Read();
 assert(now.reason==A::CloseReason::Explicit&&now.admission_closed_ns==20&&now.deadline_ns==A::WindowNs);
 assert(T(now,K::PendingPublication).wall_ns==99&&T(now,K::PendingPublication).thread_cpu_ns==4);
 assert(T(now,K::PendingPublication).late==1&&now.settled);
}
''')

    def test_invalid_clocks_parent_owner_moves_and_zero_allocation_scopes(self):
        self.execute(self.prefix() + r'''
#include <cstdlib>
bool no_alloc{};void* operator new(size_t n){assert(!no_alloc);if(auto*p=std::malloc(n?n:1))return p;std::abort();}
void operator delete(void*p)noexcept{std::free(p);}void operator delete(void*p,size_t)noexcept{std::free(p);}
struct Clock{static inline unsigned reads{};static inline Stamp current{};
 static Stamp Read()noexcept{++reads;return current;}};
int main(){
 A a,b;using Scope=A::Scope<Clock>;no_alloc=true;
 {Scope off(a,K::Dcb);assert(!off.Receipt());}assert(Clock::reads==0);
 assert(a.Arm(true,10)&&b.Arm(true,10));
 assert(!a.Begin(K::Dcb,S(9)));assert(!a.Begin(K::Dcb,S(10,0,0)));
 assert(!a.Begin(K::Dcb,S(10,0,1,false)));assert(!a.Begin(K::Count,S(10)));
 auto p=a.Begin(K::Dcb,S(20,10));assert(p);
 assert(!a.Begin(K::Graphics,S(19,10),&p));assert(!a.Begin(K::Graphics,S(21,11,2),&p));
 assert(!a.Begin(K::Graphics,S(21,9),&p));
 assert(!b.Begin(K::Graphics,S(21,11),&p));
 auto child=a.Begin(K::Graphics,S(21,11),&p);assert(child);
 assert(!b.End(child,S(22,12)));assert(child);
 assert(!a.End(child,S(22,12,2)));assert(!child); // Cross-threadCPU never subtracted.
 assert(a.End(p,S(40,20)));assert(!a.Begin(K::Graphics,S(41,21),&p));
 for(unsigned mode=0;mode<5;++mode){auto t=a.Begin(K::GuestReadAll,S(50,50));assert(t);
  auto end=mode==0?S(49,51):mode==1?S(51,49):mode==2?S(51,51,1,false):
   mode==3?S(50+A::MaxSpanNs+1,51):S(51,50+A::MaxSpanNs+1);
  assert(!a.End(t,end));}
 {auto t=a.Begin(K::GuestWriteAll,S(60,60));assert(t);auto moved=std::move(t);assert(!t&&moved);}
 {auto first=a.Begin(K::Flip,S(60));auto second=a.Begin(K::Acb,S(60));
  second=std::move(first);assert(!first&&second);assert(a.End(second,S(62)));}
 Clock::current=S(100,30);{Scope first(a,K::Draw);assert(first.Receipt());
  auto second=std::move(first);Clock::current=S(140,42);assert(second.Finish());assert(!second.Finish());}
 assert(Clock::reads==2);
 Clock::current=S(200,40);{Scope cross(a,K::Draw);Clock::current=S(210,1000,2);}
 assert(a.Stop(300)&&b.Stop(300));auto s=a.Read();assert(s.settled&&b.Read().settled);
 assert(T(s,K::Graphics).wrong_thread==1&&T(s,K::Graphics).completed==0&&T(s,K::Graphics).wall_ns==0);
 assert(T(s,K::GuestReadAll).invalid_clock==5&&T(s,K::GuestReadAll).wall_ns==0);
 assert(T(s,K::GuestWriteAll).abandoned==1&&T(s,K::Acb).abandoned==1);
 assert(T(s,K::Draw).admitted==2&&T(s,K::Draw).completed==1&&T(s,K::Draw).wrong_thread==1);
 assert(T(s,K::Draw).wall_ns==40&&T(s,K::Draw).thread_cpu_ns==12);
 assert(s.invalid_starts==4&&s.invalid_parents==4);
 {Scope closed(a,K::Draw);}assert(Clock::reads==4);no_alloc=false;
}
''')

    def test_parallel_open_receipts_close_race_bounds_and_overflow_proof(self):
        self.execute(self.prefix() + r'''
#include <thread>
#include <barrier>
int main(){
 A a;assert(a.Arm(true,100));std::barrier opened(9),finish(9);std::array<std::thread,8> threads;
 for(unsigned i=0;i<8;++i)threads[i]=std::thread([&,i]{
  auto outer=a.Begin(K::Dcb,S(100,10,i+1));assert(outer);opened.arrive_and_wait();finish.arrive_and_wait();
  assert(a.End(outer,S(100+A::WindowNs+100+i,30+i,i+1)));});
 opened.arrive_and_wait();assert(a.Stop(100+A::WindowNs));auto s=a.Read();
 assert(!s.settled&&s.open_or_reserving==8&&T(s,K::Dcb).open==8);
 finish.arrive_and_wait();for(auto& t:threads)t.join();s=a.Read();
 assert(s.settled&&s.admissions==8&&T(s,K::Dcb).completed==8&&T(s,K::Dcb).late==8);
 assert(T(s,K::Dcb).wall_ns==8*A::WindowNs+828&&T(s,K::Dcb).thread_cpu_ns==188);
 assert(T(s,K::Dcb).max_wall_ns==A::WindowNs+107&&T(s,K::Dcb).max_thread_cpu_ns==27);
 A raced;assert(raced.Arm(true,0));std::barrier start(9);
 for(unsigned i=0;i<8;++i)threads[i]=std::thread([&,i]{start.arrive_and_wait();
  for(unsigned n=0;n<10000;++n){auto t=raced.Begin(K::DrawRecord,S(n,2*n,i+1));
   if(t)assert(raced.End(t,S(n+1,2*n+1,i+1)));}});
 start.arrive_and_wait();raced.Stop(A::WindowNs);for(auto& t:threads)t.join();s=raced.Read();
 assert(s.settled&&T(s,K::DrawRecord).open==0&&s.admissions==T(s,K::DrawRecord).completed);
 assert(T(s,K::DrawRecord).admitted==T(s,K::DrawRecord).closed);
 A bounded;assert(bounded.Arm(true,0));
 for(uint64_t i=0;i<A::MaxAdmissions;++i){auto t=bounded.Begin(K::Draw,S(0));assert(t);
  assert(bounded.End(t,S(A::MaxSpanNs,A::MaxSpanNs)));}
 assert(!bounded.Begin(K::Draw,S(0)));s=bounded.Read();
 assert(s.settled&&s.reason==A::CloseReason::Capacity&&s.admissions==A::MaxAdmissions);
 assert(s.capacity_refusals==1&&T(s,K::Draw).completed==A::MaxAdmissions);
 assert(T(s,K::Draw).wall_ns==A::MaxSpanNs*A::MaxAdmissions&&T(s,K::Draw).wall_ns<=UINT64_MAX);
 assert(T(s,K::Draw).late==A::MaxAdmissions); // Long tails counted, not clipped.
}
''')

    def test_ps4_header_preprocesses_to_no_new_tokens(self):
        compiler, env, msvc = support.compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-bounded-accounting-ps4-') as directory:
            cpp = Path(directory) / 'test.cpp'
            cpp.write_text('#include "' + HEADER.as_posix() + '"\nint unchanged_ps4_token;\n')
            args = ['/EP', str(cpp)] if msvc else ['-E', '-P', str(cpp)]
            result = subprocess.run(compiler + args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            tokens = re.sub(r'^\s*#pragma once\s*$', '', result.stdout, flags=re.M)
            self.assertEqual(re.findall(r'\w+|[^\s]', tokens),
                             ['int', 'unchanged_ps4_token', ';'])


if __name__ == '__main__':
    unittest.main()
