"""Execute exact driver identities and existing D9 policy parity."""
import os,subprocess,tempfile,unittest
from pathlib import Path
from tests.test_pthread_cond_deadline_execution import compiler_command
ROOT=Path(__file__).resolve().parents[1]
PROFILE_ROOT=ROOT
SOURCE=r'''
#include <cassert>
#include <cstdio>
#include <string>
#include <tuple>
#include "video_core/renderer_vulkan/vk_capability_profile.h"
using namespace Vulkan;
auto memory(const MemoryPolicy&p){return std::tuple(p.preferred_large_heap_block_size,p.budget_accounting,p.residency_retirement,p.bda_page_table.mode,p.bda_page_table.descriptor_segments,p.bda_page_table.descriptor_segment_size,p.upload_reservation,p.upload_reservation_scope);}
auto bda(const BdaPageTablePolicy&p){return std::tuple(p.mode,p.descriptor_segments,p.descriptor_segment_size);}
int main(){
 constexpr auto d9=MobileDriverBuild::MesaTurnipA750Da14d65e44Ib32RolloverBoStats;
 constexpr auto family=MobileDriverFamily::MesaTurnip;
 const auto route=GpuCompatibilityRoute::Adreno750MesaTurnip;
 unsigned comparisons=0;
 for(auto pair : {std::pair(MobileDriverBuild::MesaTurnipA750ReconstructedD9NirControl,MesaTurnipA750ReconstructedD9NirControlSha256),std::pair(MobileDriverBuild::MesaTurnipA750ReconstructedD9NirOwnership,MesaTurnipA750ReconstructedD9NirOwnershipSha256)}){
  auto build=pair.first;auto hash=pair.second;
  assert(hash.size()==64);
  assert(ResolveMobileDriverBuild(family,QualcommVendorId,Adreno750DeviceId,0x06802001,hash)==build);
  assert(ResolveMobileDriverBuild(family,QualcommVendorId,Adreno750DeviceId,0x06802002,hash)==MobileDriverBuild::Unknown);
  for(auto wrongFamily:{MobileDriverFamily::Unknown,MobileDriverFamily::QualcommProprietary,MobileDriverFamily::ArmProprietary})
   assert(ResolveMobileDriverBuild(wrongFamily,QualcommVendorId,Adreno750DeviceId,0x06802001,hash)==MobileDriverBuild::Unknown);
  for(auto device:{Adreno840DeviceId,u32(0),Adreno750DeviceId+1})
   assert(ResolveMobileDriverBuild(family,QualcommVendorId,device,0x06802001,hash)==MobileDriverBuild::Unknown);
  assert(ResolveMobileDriverBuild(family,ArmVendorId,Adreno750DeviceId,0x06802001,hash)==MobileDriverBuild::Unknown);
  std::string bad(hash);bad[0]=bad[0]=='0'?'1':'0';
  for(std::string_view wrong:{std::string_view(bad),hash.substr(0,63),std::string_view{}})
   assert(ResolveMobileDriverBuild(family,QualcommVendorId,Adreno750DeviceId,0x06802001,wrong)==MobileDriverBuild::Unknown);
  assert(IsMesaTurnipA750D9LineageBuild(build));
  assert(ResolveMobileDriverBuildPolicyState(build)==MobileDriverBuildPolicyState::Candidate);
  assert(!HasProductDefaultA750TurnipComposedMemoryPolicy(build));
  assert(MobileDriverBuildName(build)!=MobileDriverBuildName(d9));
  for(unsigned flags=0;flags<64;++flags){
   auto a=ResolveMobileMemoryPolicy(family,QualcommVendorId,Adreno750DeviceId,d9,flags&1,flags&2,flags&4,flags&8,flags&16,flags&32);
   auto b=ResolveMobileMemoryPolicy(family,QualcommVendorId,Adreno750DeviceId,build,flags&1,flags&2,flags&4,flags&8,flags&16,flags&32);
   assert(memory(a)==memory(b));++comparisons;
   if(!(flags&2)&&(flags&(8|16)))assert(b.preferred_large_heap_block_size==32ULL*1024*1024);
   if(flags&2)assert(b.preferred_large_heap_block_size==0);
  }
  for(unsigned flags=0;flags<32;++flags)for(u64 range:{0ULL,64ULL<<20,128ULL<<20,256ULL<<20}){
   auto a=ResolveBdaPageTablePolicy(family,QualcommVendorId,Adreno750DeviceId,d9,flags&1,flags&2,flags&4,flags&8,range,flags&16);
   auto b=ResolveBdaPageTablePolicy(family,QualcommVendorId,Adreno750DeviceId,build,flags&1,flags&2,flags&4,flags&8,range,flags&16);
   assert(bda(a)==bda(b));++comparisons;
   if(!(flags&8)||(flags&4)||range!=(128ULL<<20))assert(b.mode==BdaPageTableMode::FlatResident);
  }
  for(bool requested:{false,true}){
   auto a=ResolveDescriptorBindingPolicy(route,d9,requested),b=ResolveDescriptorBindingPolicy(route,build,requested);
   assert(a.allow_exact_write_dedup_ab==b.allow_exact_write_dedup_ab&&a.legacy_allocation_batch==b.legacy_allocation_batch);
   assert(EnableExactA750TurnipD9ResidencyTelemetry(route,build,requested)==EnableExactA750TurnipD9ResidencyTelemetry(route,d9,requested));
   assert(!EnableExactA750TurnipD9ResidencyTelemetry(GpuCompatibilityRoute::Adreno840MesaTurnip,build,requested));
  }
 }
 assert(MobileDriverBuildName(MobileDriverBuild::MesaTurnipA750ReconstructedD9NirControl)!=MobileDriverBuildName(MobileDriverBuild::MesaTurnipA750ReconstructedD9NirOwnership));
 assert(ResolveMobileDriverBuild(family,QualcommVendorId,Adreno750DeviceId,0x06802001,MesaTurnipA750Da14d65e44Ib32RolloverBoStatsSha256)==d9);
 // Stripped copies are separately hashed artifacts and are not silently admitted.
 for(auto hash:{"3448c32383851ebb41704aca24b71bc8c0bf1dfe6590e88eab9a5085e5c6d7b0","a956343cc2e72d209af314aaf55813d16d7991132582c6d2af9654f62f13211f"})
  assert(ResolveMobileDriverBuild(family,QualcommVendorId,Adreno750DeviceId,0x06802001,hash)==MobileDriverBuild::Unknown);
 for(u32 api:{VulkanApiVersion10,VulkanApiVersion11,VulkanApiVersion12,VulkanApiVersion13,VulkanApiVersion14})for(bool ext:{false,true}){
  assert(SelectPromotedRoute(api,VulkanApiVersion13,ext,false,CapabilityRoute::Unavailable)==CapabilityRoute::Unavailable);
 }
 printf("PASS exact paired identities, %u D9 memory/BDA comparisons, feature/disable/foreign/unknown/stripped negatives\n",comparisons);
}
'''
class TurnipNirPairPolicyExecutionTests(unittest.TestCase):
 def test_exact_identity_and_d9_policy_parity(self):
  with tempfile.TemporaryDirectory(prefix='lsx4-turnip-pair-profile-')as td:
   td=Path(td);src=td/'profile.cpp';exe=td/'profile.exe';src.write_text(SOURCE)
   command,env,msvc=compiler_command()
   includes=[PROFILE_ROOT/'funnel-arm/src',ROOT/'funnel-arm/src']
   flags=([*[f'/I{x}'for x in includes],str(src),f'/Fe:{exe}',f'/Fo:{td}/profile.obj']if msvc else [*[f'-I{x}'for x in includes],str(src),'-o',str(exe)])
   result=subprocess.run(command+flags,cwd=td,env=env,capture_output=True,text=True,timeout=90)
   self.assertEqual(result.returncode,0,result.stdout+result.stderr)
   result=subprocess.run([str(exe)],cwd=td,capture_output=True,text=True,timeout=20)
   self.assertEqual(result.returncode,0,result.stdout+result.stderr)
   self.assertIn('PASS exact paired identities, 384 D9 memory/BDA comparisons',result.stdout)
if __name__=='__main__':unittest.main()
