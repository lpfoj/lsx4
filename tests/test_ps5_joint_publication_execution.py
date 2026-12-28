"""Execute the production joint-publication policy with deterministic queue owners."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / 'src/executor/ps5_desktop/gen5_joint_publication.h'


class JointPublicationExecution(unittest.TestCase):
    def execute(self, body):
        compiler, env, msvc = execution.compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-joint-publication-') as directory:
            cpp, exe = Path(directory) / 'test.cpp', Path(directory) / 'test.exe'
            cpp.write_text('#include "' + HEADER.as_posix() + '"\n' + r'''
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <vector>
using namespace Lsx4::Ps5Desktop;
using Plan=Gen5JointPublicationPlan<unsigned,unsigned>;
using Completion=Gen5JointPublicationCompletion;
''' + body)
            args = [str(cpp), f'/Fe:{exe}'] if msvc else [str(cpp), '-o', str(exe)]
            result = subprocess.run(compiler + args, cwd=directory, env=env,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(exe)], cwd=directory, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_exact_bounded_order_and_refusals(self):
        self.execute(r'''
int main() {
 assert(Gen5JointPublicationAllocationFits(0,Gen5JointPublicationExtraBytes));
 assert(Gen5JointPublicationAllocationFits(Gen5JointPublicationExtraBytes,0));
 assert(!Gen5JointPublicationAllocationFits(1,Gen5JointPublicationExtraBytes));
 assert(!Gen5JointPublicationAllocationFits(SIZE_MAX,0));
 assert(!Gen5JointPublicationAllocationFits(0,UINT64_MAX));
 std::array<unsigned,17> commands{};
 for(unsigned i=0;i<commands.size();++i) commands[i]=i+1;
 auto build=[&](bool enabled,bool setup,size_t count,size_t bytes,unsigned pub=99,unsigned fence=100){
  return Plan::Build(enabled,setup,std::span<const unsigned>(commands).first(count),bytes,pub,fence);
 };
 auto p=build(true,true,16,Gen5DeferredDrawBytes);
 assert(p.Ready()&&p.Commands().size()==17&&p.PublicationFence()==100);
 for(unsigned i=0;i<16;++i) assert(p.Commands()[i]==i+1);
 assert(p.Commands().back()==99);
 assert(build(false,true,2,10).Admission()==Gen5JointPublicationAdmission::Off);
 assert(build(true,true,0,10).Admission()==Gen5JointPublicationAdmission::NoDeferredDraws);
 assert(build(true,false,2,10).Admission()==Gen5JointPublicationAdmission::SetupUnavailable);
 assert(build(true,true,17,10).Admission()==Gen5JointPublicationAdmission::DrawLimit);
 assert(build(true,true,2,Gen5DeferredDrawBytes+1).Admission()==Gen5JointPublicationAdmission::ByteLimit);
 assert(build(true,true,2,SIZE_MAX).Admission()==Gen5JointPublicationAdmission::ByteLimit);
 assert(build(true,true,2,0,0).Admission()==Gen5JointPublicationAdmission::InvalidHandle);
 assert(build(true,true,2,0,99,0).Admission()==Gen5JointPublicationAdmission::InvalidHandle);
 assert(build(true,true,2,0,1).Admission()==Gen5JointPublicationAdmission::DuplicateCommand);
 commands[1]=commands[0];
 assert(build(true,true,2,0).Admission()==Gen5JointPublicationAdmission::DuplicateCommand);
 commands[1]=0;
 assert(build(true,true,2,0).Admission()==Gen5JointPublicationAdmission::InvalidHandle);
}
''')

    def test_joint_single_final_fence_fresh_publication_and_all_owners(self):
        self.execute(r'''
int main() {
 const std::array<unsigned,3> commands{11,12,13};
 const auto p=Plan::Build(true,true,commands,Gen5DeferredDrawBytes,20,30);
 bool draw_owners=true,publication_owner=true,inflight=false,retired=false;
 unsigned submits=0,waits=0,old_calls=0,source_reads=0,writes=0,cache_returns=0;
 std::vector<unsigned> events;
 std::array<uint8_t,8> guest{1,2,3,4,5,6,7,8},gpu{9,9,9,9,0,0,0,0};
 auto result=Gen5SubmitJointPublication(p,[&]{++old_calls;return true;},[&]{
   ++old_calls;return Completion::Retired;
  },[&](std::span<const unsigned> ordered,unsigned fence){
   assert(draw_owners&&publication_owner&&!retired&&fence==30);
   assert((std::vector<unsigned>(ordered.begin(),ordered.end())==std::vector<unsigned>{11,12,13,20}));
   ++submits;inflight=true;events.push_back(1);
   // Every draw executes before the readback, and all owners remain pinned.
   for(unsigned command:ordered){assert(inflight&&draw_owners&&publication_owner);events.push_back(command);}
   ++waits;assert(fence==30&&draw_owners&&publication_owner);
   // Guest padding changes while GPU work runs; it must be sampled AFTER this fence.
   guest[6]=66;guest[7]=77;inflight=false;retired=true;events.push_back(2);
   return Completion::Retired;
  },[&](bool success){
   assert(success&&retired&&!inflight&&draw_owners);draw_owners=false;++cache_returns;events.push_back(3);
  });
 assert(result.joint_attempted&&result.CanPublish()&&result.CanReleasePublication());
 assert(submits==1&&waits==1&&old_calls==0&&cache_returns==1);
 // The ordinary post-fence full fresh source/active merge/full canonical write stays intact.
 if(result.CanPublish()){
  assert(retired&&!inflight&&publication_owner);++source_reads;auto fresh=guest;
  std::copy_n(gpu.begin(),4,fresh.begin());guest=fresh;++writes;events.push_back(4);
 }
 assert(source_reads==1&&writes==1&&guest[0]==9&&guest[6]==66&&guest[7]==77);
 assert((events==std::vector<unsigned>{1,11,12,13,20,2,3,4}));
 publication_owner=false;assert(!publication_owner);
}
''')

    def test_setup_off_and_failure_never_resubmit_or_release_pending(self):
        self.execute(r'''
int main() {
 const std::array<unsigned,2> commands{11,12};
 for(bool enabled:{false,true}){
  // Unavailable optional setup (including its allocation failure) runs old Drain
  // before old setup/publication; it is not a failed draw or an early publication.
  const auto p=Plan::Build(enabled,false,commands,32,20,30);
  std::vector<unsigned> events;bool retired=false;
  auto r=Gen5SubmitJointPublication(p,[&]{events.push_back(1);retired=true;return true;},[&]{
    assert(retired);events.push_back(2);return Completion::Retired;
   },[&](auto,auto){assert(false);return Completion::Pending;},[&](bool){assert(false);});
  assert(!r.joint_attempted&&r.CanPublish()&&(events==std::vector<unsigned>{1,2}));
  events.clear();
  r=Gen5SubmitJointPublication(p,[&]{events.push_back(1);return false;},[&]{assert(false);return Completion::Retired;},
    [&](auto,auto){assert(false);return Completion::Pending;},[&](bool){assert(false);});
  assert(r.old_drain_failed&&!r.CanPublish()&&r.CanReleasePublication()&&events.size()==1);
 }
 const auto p=Plan::Build(true,true,commands,32,20,30);
 for(auto c:{Completion::Rejected,Completion::RetiredError,Completion::DeviceLost,Completion::Pending,
             static_cast<Completion>(99)}) {
  unsigned attempts=0,releases=0;bool owners=true;
  auto r=Gen5SubmitJointPublication(p,[&]{assert(false);return true;},[&]{assert(false);return Completion::Retired;},
   [&](auto ordered,auto fence){++attempts;assert(owners&&ordered.back()==20&&fence==30);return c;},
   [&](bool success){assert(!success&&owners);owners=false;++releases;});
  assert(r.joint_attempted&&attempts==1&&!r.CanPublish());
  if(c==Completion::Pending||c==static_cast<Completion>(99)){
   assert(owners&&!releases&&!r.CanReleasePublication());
  }else{assert(!owners&&releases==1&&r.CanReleasePublication());}
 }
 // A timeout is still Pending while submitted owners can be referenced. Only
 // the existing blocking adapter's REAL drain can turn it into Retired/Error.
 bool held=true,drain_proved=false;
 auto r=Gen5SubmitJointPublication(p,[]{assert(false);return true;},[]{assert(false);return Completion::Retired;},
  [&](auto,auto){assert(held);drain_proved=true;return Completion::RetiredError;},
  [&](bool success){assert(drain_proved&&held&&!success);held=false;});
 assert(!held&&!r.CanPublish()&&r.CanReleasePublication());
}
''')


if __name__ == '__main__':
    unittest.main()
