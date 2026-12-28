"""Execute actual scoped-accounting provider/hooks, without Android or Vulkan IO."""
from pathlib import Path
import hashlib
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
BASE = Path('F:/lsx4-astro-diagnostics-20261010/sons-pipeline-bundle-built-source-20261017')
SOURCE = ROOT / 'src/executor/ps5_desktop'
HEADER = SOURCE / 'ps5_stage_accounting_runtime.h'
RUNTIME = (SOURCE / 'runtime_api.cpp').read_text()
PRESENTER = (SOURCE / 'vulkan_presenter.cpp').read_text()


class RuntimeStageAccounting(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def prefix(self):
        return '#define LSX4_PS5_DESKTOP_PATH 1\n#define __ANDROID__ 1\n#include "' + HEADER.as_posix() + '"\n' + r'''
#include <cassert>
#include <cerrno>
#include <cstdint>
#include <stdexcept>
using namespace Lsx4::Ps5Desktop;
using A=Ps5BoundedStageAccounting;using K=Ps5StageKey;
namespace Lsx4::Ps5Desktop {extern "C" {Ps5StageAccountingState g_ps5_stage_accounting;}}
const Ps5StageTotals& T(const A::Snapshot&s,K k){return s.keys[size_t(k)];}
'''

    def fake_clock(self):
        return r'''
uint64_t wall=100,cpu=10,tid=1,reads{};bool valid=true,withdraw_on_read=false;
namespace Lsx4::Ps5Desktop {Ps5StageStamp Ps5ReadStageAccountingClock()noexcept{
 ++reads;if(withdraw_on_read){withdraw_on_read=false;Ps5SetStageAccountingSelection(false);}
 return {wall,cpu,tid,valid};}}
'''

    def test_actual_provider_preserves_errno_and_reports_failures(self):
        provider = support.block(RUNTIME, 'Ps5StageStamp Ps5ReadStageAccountingClock()')

        provider = provider.replace('clock_gettime(', 'TestClock(').replace('syscall(', 'TestSyscall(').replace('timespec', 'TestTimespec')
        self.execute(self.prefix() + r'''
constexpr int CLOCK_MONOTONIC=1,CLOCK_THREAD_CPUTIME_ID=2,SYS_gettid=3;
struct TestTimespec {int64_t tv_sec,tv_nsec;};
int calls{},failure{};long thread=91;
TestTimespec wall_time{7,123},cpu_time{2,456};
int TestClock(int kind,TestTimespec*out){++calls;errno=800+kind;*out=kind==1?wall_time:cpu_time;
 return failure==kind?-1:0;}
long TestSyscall(int kind){assert(kind==SYS_gettid);++calls;errno=999;return failure==3?-1:thread;}
namespace Lsx4::Ps5Desktop {
''' + provider + r'''
}
int main(){
 errno=47;auto s=Ps5ReadStageAccountingClock();assert(errno==47&&calls==3&&s.valid);
 assert(s.wall_ns==7000000123&&s.thread_cpu_ns==2000000456&&s.thread_identity==91);
 for(failure=1;failure<=3;++failure){errno=48;assert(!Ps5ReadStageAccountingClock().valid&&errno==48);}
 failure=0;wall_time.tv_nsec=1000000000;assert(!Ps5ReadStageAccountingClock().valid);
 wall_time={-1,0};assert(!Ps5ReadStageAccountingClock().valid);
 wall_time={INT64_MAX,0};assert(!Ps5ReadStageAccountingClock().valid);
 wall_time={0,0};cpu_time={0,-1};assert(!Ps5ReadStageAccountingClock().valid);
 cpu_time={0,0};thread=0;assert(!Ps5ReadStageAccountingClock().valid);thread=91;
 s=Ps5ReadStageAccountingClock();assert(s.valid&&s.wall_ns==0&&s.thread_cpu_ns==0);
 assert(g_ps5_stage_accounting.stamp_reads==10&&g_ps5_stage_accounting.stamp_failures==8);
}
''')

    def test_actual_arm_cursor_errors_full_tail_and_closed_zero_os_reads(self):

        self.execute(self.prefix() + self.fake_clock() + r'''
int early(bool fail){Ps5StageScope draw{K::Graphics};Ps5StageCursor cursor{K::DrawSnapshotState,&draw.Receipt()};
 wall+=20;cpu+=2;cursor.Advance(K::DrawPipeline);wall+=30;cpu+=3;
 if(fail)throw std::runtime_error("host double");return 7;}
int main(){
 Ps5SetStageAccountingSelection(false);Ps5ArmStageAccountingAtDcb();
 {Ps5StageScope off{K::Graphics};Ps5StageCursor c{K::DrawSnapshotState};c.Advance(K::DrawPipeline);}
 assert(reads==0);Ps5SetStageAccountingSelection(true);assert(reads==0&&!g_ps5_stage_accounting.accounting.MayBegin());
 Ps5ArmStageAccountingAtDcb();assert(reads==1&&g_ps5_stage_accounting.accounting.MayBegin());
 Ps5ArmStageAccountingAtDcb();assert(reads==1);
 assert(early(false)==7);try{early(true);assert(false);}catch(const std::runtime_error&){}
 auto s=g_ps5_stage_accounting.accounting.Read();
 assert(T(s,K::Graphics).completed==2&&T(s,K::Graphics).wall_ns==100&&T(s,K::Graphics).thread_cpu_ns==10);
 assert(T(s,K::DrawSnapshotState).completed==2&&T(s,K::DrawSnapshotState).wall_ns==40);
 assert(T(s,K::DrawPipeline).completed==2&&T(s,K::DrawPipeline).wall_ns==60);
 // Five reads per draw: enclosing begin, cursor begin, shared advance, cursor/end, enclosing/end.
 assert(reads==11&&s.invalid_parents==0&&s.open_or_reserving==0);
 {Ps5StageScope tail{K::PendingPublication};
  wall=100+A::WindowNs;cpu+=4;{Ps5StageScope deadline{K::Graphics};}
  const auto closed_reads=reads;Ps5ArmStageAccountingAtDcb();{Ps5StageScope closed{K::Graphics};}
  Ps5SetStageAccountingSelection(false);assert(reads==closed_reads);
  wall+=500;cpu+=5;}
 s=g_ps5_stage_accounting.accounting.Read();assert(s.settled&&s.reason==A::CloseReason::Deadline);
 assert(T(s,K::PendingPublication).late==1&&T(s,K::PendingPublication).wall_ns==A::WindowNs+400);
 const auto done=reads;Ps5SetStageAccountingSelection(true);Ps5ArmStageAccountingAtDcb();
 {Ps5StageScope closed{K::Dcb};}assert(reads==done);
}
''')
        self.execute(self.prefix() + self.fake_clock() + r'''
int main(){Ps5SetStageAccountingSelection(true);valid=false;Ps5ArmStageAccountingAtDcb();
 assert(reads==1&&g_ps5_stage_accounting.arm_failures==1);valid=true;Ps5ArmStageAccountingAtDcb();
 assert(reads==1&&!g_ps5_stage_accounting.accounting.MayBegin());}
''')
        self.execute(self.prefix() + self.fake_clock() + r'''
int main(){Ps5SetStageAccountingSelection(true);Ps5ArmStageAccountingAtDcb();
 {Ps5StageScope outer{K::Dcb};wall+=5;cpu+=3;Ps5SetStageAccountingSelection(false);
  assert(!g_ps5_stage_accounting.accounting.MayBegin());wall+=7;cpu+=2;}
 auto s=g_ps5_stage_accounting.accounting.Read();assert(s.settled&&T(s,K::Dcb).late==1&&T(s,K::Dcb).wall_ns==12);
}
''')
        self.execute(self.prefix() + self.fake_clock() + r'''
int main(){Ps5SetStageAccountingSelection(true);withdraw_on_read=true;Ps5ArmStageAccountingAtDcb();
 assert(reads==1&&!g_ps5_stage_accounting.eligible&&!g_ps5_stage_accounting.accounting.MayBegin());
 {Ps5StageScope off{K::Dcb};Ps5StageCursor cursor{K::DrawSnapshotState};}assert(reads==1);
 Ps5SetStageAccountingSelection(true);Ps5ArmStageAccountingAtDcb();assert(reads==1);}
''')
        self.execute(self.prefix() + self.fake_clock() + r'''
int main(){Ps5SetStageAccountingSelection(true);Ps5ArmStageAccountingAtDcb();
 {Ps5StageScope tail{K::Dcb};Ps5StageCursor cursor{K::DrawSnapshotState,&tail.Receipt()};
  valid=false;Ps5SetStageAccountingSelection(false);const auto before=reads;
  assert(!g_ps5_stage_accounting.eligible&&g_ps5_stage_accounting.accounting.MayBegin());
  for(unsigned i=0;i<4;++i)Ps5SetStageAccountingSelection(false);assert(reads==before);
  {Ps5StageScope off{K::Graphics};Ps5StageCursor off_cursor{K::DrawPipeline};}assert(reads==before);
  valid=true;wall+=5;cpu+=2;cursor.Advance(K::DrawPipeline);assert(reads==before+1);
  {Ps5StageScope still_off{K::Graphics};}assert(reads==before+1);}
 auto s=g_ps5_stage_accounting.accounting.Read();assert(T(s,K::Dcb).completed==1&&s.open_or_reserving==0);
 assert(T(s,K::DrawPipeline).admitted==0&&T(s,K::Graphics).admitted==0);}
''')

    def test_actual_api_wrappers_preserve_single_call_arguments_results_and_exceptions(self):
        pattern = (r'#if defined\(LSX4_PS5_DESKTOP_PATH\) && defined\(__ANDROID__\)\s*'
                   r'Ps5StageScope (stage_api_\d+)\{Ps5StageKey::(\w+)\};\s*#endif\s*'
                   r'(.*?)#if defined\(LSX4_PS5_DESKTOP_PATH\) && defined\(__ANDROID__\)\s*'
                   r'\1.Finish\(\);\s*#endif')
        wrappers = list(re.finditer(pattern, PRESENTER, re.S))
        self.assertEqual(len(wrappers), 12)
        bodies = []
        expected_keys = []
        for i, match in enumerate(wrappers):
            body = match.group(0)
            if not re.search(r'(?:const )?auto result = ', match.group(3)):
                body = 'int result=-999;\n' + body
            bodies.append('int run' + str(i) + '(){\n' + body + '\nreturn result;}')
            expected_keys.append('K::' + match.group(2))
        self.execute(self.prefix() + self.fake_clock() + r'''
struct P {int device=12,queue=13,fence=14;int (*wait_semaphores)(int,const int*,uint64_t);}presenter;
int fence=14,submit=15,wait_info=16,fallback_fence=17;bool use_timeline=false;
int upload_submit=19,dispatch_submit=20,output_submit=21;
constexpr int VK_TRUE=1,VK_NULL_HANDLE=0;uint64_t timeout_ns=18;
unsigned calls{};int result_code{};bool throw_api{};
int Call(){++calls;wall+=100;cpu+=3;errno=71;if(throw_api)throw std::runtime_error("API double");return result_code;}
int vkDeviceWaitIdle(int d){assert(d==12);return Call();}
int vkQueueWaitIdle(int q){assert(q==13);return Call();}
int vkWaitForFences(int d,unsigned n,const int*f,int all,uint64_t ns){assert(d==12&&n==1&&f==&fence&&all==1&&ns==18);return Call();}
int vkQueueSubmit(int q,unsigned n,const int*s,int f){assert(q==13&&n==1&&
 (s==&submit||s==&upload_submit||s==&dispatch_submit||s==&output_submit)&&(f==14||f==17||f==0));return Call();}
int Wait(int d,const int*w,uint64_t ns){assert(d==12&&w==&wait_info&&ns==18);return Call();}
''' + '\n'.join(bodies) + r'''
int main(){presenter.wait_semaphores=Wait;
 int(*const runs[])()={RUNS};const K keys[]={KEYS};
 // OFF observes no OS clock and every original API/result still occurs.
 for(auto run:runs){result_code=-7;assert(run()==-7&&errno==71);}assert(reads==0&&calls==12);
 Ps5SetStageAccountingSelection(true);Ps5ArmStageAccountingAtDcb();
 for(unsigned i=0;i<12;++i)for(int result:{0,-1,2}){result_code=result;const auto before=calls;
  auto prior=g_ps5_stage_accounting.accounting.Read();assert(runs[i]()==result&&calls==before+1&&errno==71);
  auto after=g_ps5_stage_accounting.accounting.Read();assert(T(after,keys[i]).completed==T(prior,keys[i]).completed+1);
  assert(T(after,keys[i]).wall_ns==T(prior,keys[i]).wall_ns+100&&T(after,keys[i]).thread_cpu_ns==T(prior,keys[i]).thread_cpu_ns+3);}
 throw_api=true;try{runs[0]();assert(false);}catch(const std::runtime_error&){}
 assert(g_ps5_stage_accounting.accounting.Read().open_or_reserving==0);
}
'''.replace('RUNS', ','.join('&run'+str(i) for i in range(12))).replace('KEYS', ','.join(expected_keys)))

    def test_actual_strict_selector_and_neutral_source_controlflow(self):
        parser = support.block(RUNTIME, 'bool Ps5MarkerAppliesToTitle(').replace('std::fopen(path, "rb")', 'OpenMarker(path)')
        gate = support.block(RUNTIME, 'bool Ps5TitleScopedDiagnosticEnabled(')
        start = PRESENTER.index('    const int stage_saved_errno = errno;')
        selection = PRESENTER[start:PRESENTER.index('#endif', start)]
        self.execute(self.prefix() + self.fake_clock() + r'''
#include <cstdio>
#include <string>
#include <string_view>
std::atomic<bool> g_ps5_marker_title_ready{false};std::string g_ps5_marker_title="PPSA28997",content;
bool exists=false;
FILE* OpenMarker(const char*path){assert(std::string(path)=="/data/user/0/app.lsx4.android/files/lsx4-home/diag-ps5-stage-accounting-scoped");
 errno=999;if(!exists)return nullptr;FILE*f=std::tmpfile();assert(f);std::fwrite(content.data(),1,content.size(),f);std::rewind(f);return f;}
''' + parser + '\n' + gate + '\nvoid refresh(){\n' + selection + r'''
}
int main(){errno=47;refresh();assert(errno==47&&!g_ps5_stage_accounting.eligible&&reads==0);
 exists=true;g_ps5_marker_title_ready=true;
 for(const char*bad:{""," ","all","PPSA289970","PPSA02929"}){content=bad;refresh();assert(!g_ps5_stage_accounting.eligible&&reads==0);}
 content="PPSA02929,PPSA28997\n";refresh();assert(g_ps5_stage_accounting.eligible&&reads==0);
 Ps5ArmStageAccountingAtDcb();assert(reads==1);exists=false;refresh();assert(!g_ps5_stage_accounting.eligible&&reads==2);
}
''')
        baseline = (BASE / 'vulkan_presenter.cpp').read_text()

        def original_tokens(text):
            text = re.sub(r'#if defined\(LSX4_PS5_DESKTOP_PATH\) && defined\(__ANDROID__\).*?#endif', '', text, flags=re.S)
            text = text.replace('#if defined(LSX4_PS5_DESKTOP_PATH)\n#include "executor/ps5_desktop/ps5_stage_accounting_runtime.h"\n#endif', '')
            return re.findall(r'\w+|[^\s]', text)






        accounting_control = Path('F:/lsx4-astro-diagnostics-20261010/sons-stage-accounting-built-source-20261017/vulkan_presenter.cpp')
        self.assertEqual(hashlib.sha256(accounting_control.read_bytes()).hexdigest(),
                         '73d6331e22c60be0b892e17a09f335ec01ad74bfb83e07cae65ccba1d9b5f73c')
        self.assertEqual(original_tokens(baseline), original_tokens(accounting_control.read_text()))
        self.assertEqual(PRESENTER.count('stage_cursor.Advance('), 5)
        self.assertEqual(PRESENTER.count('stage_cursor.Finish();'), 1)
        self.assertIn('Ps5ArmStageAccountingAtDcb();', support.block(RUNTIME, 'bool TryAgcDriverSubmitDcb('))

    def test_whole_ps4_presenter_runtime_preprocessor_exact_pinned_baselines(self):
        compiler, env, msvc = support.compiler_command()
        pins={'vulkan_presenter.cpp':'512eb06fab2059e21a472d04669e882251af4dc670164bba1749445cdd48e40b',
              'runtime_api.cpp':'a7e7966a7e2a10e31ffd6d43ed732449a69b4a810374142c9f85fa651cfc0b96'}
        with tempfile.TemporaryDirectory(prefix='lsx4-accounting-ps4-') as directory:
            cpp=Path(directory)/'compare.cpp'
            for name,sha in pins.items():
                self.assertEqual(hashlib.sha256((BASE/name).read_bytes()).hexdigest(),sha)
                outputs=[]
                for path in (BASE/name,SOURCE/name):
                    text=re.sub(r'^\s*#include[^\n]*','',path.read_text(),flags=re.M).replace('__LINE__','TEST_SOURCE_LINE')
                    cpp.write_text('#define __ANDROID__ 1\n'+text)
                    args=['/EP',str(cpp)] if msvc else ['-E','-P',str(cpp)]
                    result=subprocess.run(compiler+args,cwd=directory,env=env,capture_output=True,text=True)
                    self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                    outputs.append(re.findall(r'\w+|[^\s]',result.stdout))
                self.assertEqual(outputs[0],outputs[1],name+' PS4 token changes')

    def test_actual_publisher_and_submit_retirement_routes_with_accounting_on(self):



        from tests import test_ps5_joint_publication_wiring_execution as joint
        fixture=joint.JointPublicationWiring()
        captured=[]
        fixture.execute=captured.append
        fixture.test_real_publisher_joint_off_setup_faults_wait_errors_depth_htile_and_oracles()
        cpp=captured[0].replace('int main(){', 'int main(){\nPs5SetStageAccountingSelection(true);Ps5ArmStageAccountingAtDcb();',1)
        end=cpp.rfind('\n}')
        cpp=cpp[:end]+r'''
 assert(g_ps5_stage_accounting.accounting.Stop(wall));
 const auto accounting=g_ps5_stage_accounting.accounting.Read();assert(accounting.settled);
 for(auto key:{K::PendingPublication,K::PublicationFreshRead,K::PublicationMergeRetile,
      K::PublicationCanonicalWrite,K::DeferredDrain,K::SubmitRetire,K::QueueSubmit,
      K::FenceRetire,K::TimelineRetire,K::QueueIdleRetire}){
  const auto&t=T(accounting,key);assert(t.admitted&&t.completed==t.admitted&&t.wall_ns>0&&t.invalid_clock==0);}
 assert(accounting.invalid_parents==0&&accounting.invalid_starts==0);
'''+cpp[end:]
        clock=self.fake_clock().replace('++reads;', '++reads;wall+=10;cpu+=2;')
        pending=joint.pending.PendingRetileWiring()
        pending.execute(self.prefix()+clock+cpp)


if __name__ == '__main__':
    unittest.main()
