"""Execute production bounded-wait code with deterministic driver results."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
VK = ROOT / 'funnel-arm/src/video_core/renderer_vulkan'

class RetirementTimelineSlice(unittest.TestCase):
    def test_actual_wait_body(self):
        text = (VK/'vk_master_semaphore.cpp').read_text()
        start = text.index('bool MasterSemaphore::WaitTimelineSlice(')
        body = text[start:text.index('\nvoid MasterSemaphore::Wait(', start)]
        source = r'''
#include <cassert>
#include <algorithm>
#include <cstdint>
#include <string_view>
using u64=uint64_t;
enum class CapabilityQuirk {TimelineWaitMinimumMillisecond};
struct Profile {bool minimum_ms=false;bool HasQuirk(CapabilityQuirk)const{return minimum_ms;}};
namespace vk {
enum class Result {eSuccess,eTimeout,eErrorDeviceLost,eOtherError};
struct SemaphoreWaitInfo {unsigned semaphoreCount;const int*pSemaphores;const u64*pValues;};
}
struct Device {
 vk::Result result=vk::Result::eSuccess; mutable int calls=0;u64 expected_timeout=250000;
 vk::Result waitSemaphores(const vk::SemaphoreWaitInfo* p,u64 timeout)const {
  assert(p->semaphoreCount==1 && *p->pSemaphores==7 && *p->pValues==5);
  assert(timeout==expected_timeout); ++calls;return result;
 }
};
struct Instance { Device device;Profile profile;
 const Device& GetDevice()const{return device;}
 const Profile& GetCapabilityProfile()const{return profile;}
};
struct Semaphore {int value=7;const int& get()const{return value;}};
struct MasterSemaphore {
 bool lost=false,uses_timeline_semaphore=true;u64 completed=0,driver_completed=5;
 Instance instance;Semaphore semaphore;int refreshes=0,terminals=0;
 bool IsDeviceLost()const{return lost;}
 bool IsFree(u64 tick)const{return !lost&&completed>=tick;}
 void Refresh(){++refreshes;completed=driver_completed;}
 void MarkTerminal(vk::Result result,const char* where){
  assert(result!=vk::Result::eSuccess&&result!=vk::Result::eTimeout);
  assert(std::string_view(where)=="retirement_timeline_slice");lost=true;++terminals;
 }
 bool WaitTimelineSlice(u64,u64);
};
''' + body + r'''
int main(){
 {MasterSemaphore s;s.uses_timeline_semaphore=false;
  assert(!s.WaitTimelineSlice(5,250000));assert(s.instance.device.calls==0);}
 {MasterSemaphore s;s.lost=true;
  assert(!s.WaitTimelineSlice(5,250000));assert(s.instance.device.calls==0);}
 {MasterSemaphore s;s.completed=5;
  assert(s.WaitTimelineSlice(5,250000));assert(s.instance.device.calls==0);}
 {MasterSemaphore s;s.instance.device.result=vk::Result::eTimeout;
  assert(!s.WaitTimelineSlice(5,250000));assert(s.completed==0&&s.terminals==0);
  s.instance.device.result=vk::Result::eSuccess;
  assert(s.WaitTimelineSlice(5,250000));assert(s.completed==5&&s.refreshes==1);}
 for(auto error:{vk::Result::eErrorDeviceLost,vk::Result::eOtherError}){
  MasterSemaphore s;s.instance.device.result=error;
  assert(!s.WaitTimelineSlice(5,250000));assert(s.lost&&s.terminals==1&&s.refreshes==0);}
 {MasterSemaphore s;s.driver_completed=4;
  assert(!s.WaitTimelineSlice(5,250000));assert(s.completed==4);}
 {MasterSemaphore s;s.instance.profile.minimum_ms=true;s.instance.device.expected_timeout=1000000;
  assert(s.WaitTimelineSlice(5,250000));}
 {MasterSemaphore s;s.instance.profile.minimum_ms=true;s.instance.device.expected_timeout=5000000;
  assert(s.WaitTimelineSlice(5,5000000));}
 {MasterSemaphore s;s.instance.profile.minimum_ms=true;s.instance.device.expected_timeout=0;
  assert(s.WaitTimelineSlice(5,0));}
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-retirement-notify-') as folder:
            cpp, exe = Path(folder)/'test.cpp', Path(folder)/'test.exe'
            cpp.write_text(source)
            args = [*compiler, '/std:c++20', '/EHsc', str(cpp), '/Fe:'+str(exe)] if msvc else [*compiler, '-std=c++20', str(cpp), '-o', str(exe)]
            result = subprocess.run(args, env=env, cwd=folder, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            subprocess.run([str(exe)], check=True)

    def test_actual_quirk_profile_is_exact_and_runtime_only(self):
        source = r'''
#include "video_core/renderer_vulkan/vk_capability_profile.h"
#include <cassert>
using namespace Vulkan;
int main(){
 constexpr auto q=static_cast<u64>(CapabilityQuirk::TimelineWaitMinimumMillisecond);
 assert(ExactTimelineWaitRuntimeQuirks(MobileDriverFamily::QualcommProprietary,
                                     QualcommVendorId,Adreno840DeviceId,2150932507U)==q);
 assert(ExactTimelineWaitRuntimeQuirks(MobileDriverFamily::QualcommProprietary,
                                     QualcommVendorId,Adreno840DeviceId,2150932508U)==0);
 assert(ExactTimelineWaitRuntimeQuirks(MobileDriverFamily::QualcommProprietary,
                                     QualcommVendorId,Adreno840DeviceId,0)==0);
 assert(ExactTimelineWaitRuntimeQuirks(MobileDriverFamily::MesaTurnip,
                                     QualcommVendorId,Adreno840DeviceId,2150932507U)==0);
 assert(ExactTimelineWaitRuntimeQuirks(MobileDriverFamily::ArmProprietary,
                                     0x13b5,0,2150932507U)==0);
 assert(ExactTimelineWaitRuntimeQuirks(MobileDriverFamily::QualcommProprietary,
                                     QualcommVendorId,Adreno750DeviceId,2150932507U)==0);
 assert(PipelineStorageDriverQuirks(q)==0);
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-retirement-profile-') as folder:
            cpp, exe = Path(folder)/'test.cpp', Path(folder)/'test.exe'
            cpp.write_text(source)
            inc = str(ROOT/'funnel-arm/src')
            args = [*compiler, '/std:c++20', '/EHsc', '/I'+inc, str(cpp), '/Fe:'+str(exe)] if msvc else [*compiler, '-std=c++20', '-I'+inc, str(cpp), '-o', str(exe)]
            result = subprocess.run(args, env=env, cwd=folder, capture_output=True, text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            subprocess.run([str(exe)],check=True)

    def test_route_is_opt_in_published_bounded_ps4_only(self):
        text = (VK/'vk_scheduler.cpp').read_text()
        body = text.split('void Scheduler::RetirementPendingOpsThread(',1)[1].split('\nvoid DynamicState::Commit',1)[0]
        call = body.index('master_semaphore.WaitTimelineSlice(')
        self.assertIn('retirement_last_published_tick.load',body[:call])
        self.assertIn('master_semaphore.UsesTimelineSemaphore()',body[:call])
        self.assertIn('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)',body[:call])
        self.assertIn("WaitTimelineSlice(oldest_tick, 250'000)",body)
        self.assertIn('u32 poll_delay_us = 250;',body[call:])
        self.assertIn('std::chrono::microseconds{poll_delay_us}',body[call:])
        self.assertIn('if (ExecutorRetirementDemandPollEnabled())',body[call:])
        self.assertLess(call,body.index('op.callback()'))
        self.assertIn('outstanding->second -= batch.size()',body)
        self.assertIn('run-enable-retirement-timeline-notify-ab',text)
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled(',text)
        self.assertNotIn('CUSA00556',text)

if __name__=='__main__': unittest.main()
