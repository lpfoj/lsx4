"""Execute real retained-read authority; no page rearming or guessed epochs."""
from pathlib import Path
import unittest
from tests import test_ps5_cpu_read_residency_execution as residency
from tests import test_ps5_amm_immutable_page_watch_execution as immutable
from tests import test_exact_snapshot_retry_execution as support

ROOT=Path(__file__).resolve().parents[1]

class GpuContentProof(unittest.TestCase):
    execute=residency.CpuReadResidency.execute

    def fixture(self):
        return '#define LSX4_PS5_DESKTOP_PATH 1\n'+residency.CpuReadResidency().fixture()+ '\n#include "'+(
            ROOT/'src/executor/ps5_desktop/gen5_gpu_content_proof.h').as_posix()+'"\nusing namespace Lsx4::Ps5Desktop;\n'

    def test_actual_read_version_reuses_only_after_full_equality_and_write_revokes(self):
        self.execute(self.fixture()+r'''
int main(){
 State s;auto w=s.Create(0x38);Gen5MemoryContentProof proof;
 Gen5GpuContentProofStatistics stats;unsigned compares=0;
 std::array<uint8_t,4096> expected;
 const auto compare=[&]{++compares;return s.memory==expected;};
 assert(!s.coordinator.FindCpuReadableContent(A,4096));
 assert(!CompareGen5GpuReadableContent(s.coordinator,A,std::span(expected),proof,compare,stats));
 assert(!compares&&!proof.gpu_gate);
 w.waiter->release=true;assert(s.coordinator.HandleCpuFault(A,false));expected=s.memory;
 auto result=CompareGen5GpuReadableContent(s.coordinator,A,std::span(expected),proof,compare,stats);
 assert(result&&*result&&compares==1&&proof.gpu_gate);
 for(unsigned n=0;n<100;++n){
  result=CompareGen5GpuReadableContent(s.coordinator,A,std::span(expected),proof,compare,stats);
  assert(result&&*result);
 }
 assert(compares==1&&stats.hits==100);
 assert(s.coordinator.IsCpuReadableContent(w.ticket,A+1,4095));
 assert(!s.coordinator.IsCpuReadableContent(w.ticket,A+1,4096));
 assert(!s.coordinator.FindCpuReadableContent(A,0));
 assert(!s.coordinator.FindCpuReadableContent(UINT64_MAX-3,8));
 assert(s.coordinator.HandleCpuFault(A+4,true));s.memory[4]^=1;
 assert(!CompareGen5GpuReadableContent(s.coordinator,A,std::span(expected),proof,compare,stats));
 assert(!proof.gpu_gate&&compares==1); // caller must use the unchanged full-read fallback
 s.Close();assert(!s.coordinator.FindCpuReadableContent(A,4096));
}
''')

    def test_replacement_owner_changed_expected_and_racing_write_cannot_certify(self):
        self.execute(self.fixture()+r'''
int main(){
 State s;auto first=s.Create(0x31);first.waiter->release=true;
 assert(s.coordinator.HandleCpuFault(A,false));
 auto expected=s.memory;Gen5MemoryContentProof proof;Gen5GpuContentProofStatistics stats;unsigned calls=0;
 auto compare=[&]{++calls;return s.memory==expected;};
 assert(*CompareGen5GpuReadableContent(s.coordinator,A,std::span(expected),proof,compare,stats));
 s.Compact(first.ticket);auto second=s.Create(0x62);second.waiter->release=true;
 assert(!s.coordinator.IsCpuReadableContent(first.ticket,A,4096));
 assert(!CompareGen5GpuReadableContent(s.coordinator,A,std::span(expected),proof,compare,stats));
 assert(!proof.gpu_gate);
 assert(s.coordinator.HandleCpuFault(A,false));
 auto result=CompareGen5GpuReadableContent(s.coordinator,A,std::span(expected),proof,compare,stats);
 assert(result&&!*result&&!proof.gpu_gate); // old immutable bytes no longer match
 const auto fresh=s.memory;
 result=CompareGen5GpuReadableContent(s.coordinator,A,std::span(fresh),proof,[&]{++calls;return fresh==s.memory;},stats);
 assert(result&&*result&&proof.gpu_version==second.ticket.version);
 auto other=fresh; // a different immutable owner needs its own first comparison
 const auto before=calls;
 result=CompareGen5GpuReadableContent(s.coordinator,A,std::span(other),proof,[&]{++calls;return other==s.memory;},stats);
 assert(result&&*result&&calls==before+1);
 proof={};
 result=CompareGen5GpuReadableContent(s.coordinator,A,std::span(other),proof,[&]{
  assert(s.coordinator.HandleCpuFault(A+8,true));return true;
 },stats);
 assert(result&&*result&&!proof.gpu_gate&&stats.changed==1);
 s.Close();
}
''')

    def test_unavailable_gpu_certificate_preserves_independent_cpu_proof(self):
        self.execute(self.fixture()+r'''
int main(){
 State s;Gen5MemoryContentProof proof{7,A,91,4096,(void*)123};
 Gen5GpuContentProofStatistics stats;std::array<uint8_t,4096> expected{};
 auto result=CompareGen5GpuReadableContent(s.coordinator,A,std::span(expected),proof,[]{assert(false);return false;},stats);
 assert(!result&&proof.session==7&&proof.physical==91&&proof.expected==(void*)123);
 s.Close();
}
''')

    def test_actual_adapter_keeps_mapping_and_capture_checks_before_certificate(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        body='template<bool FreshUpload=false>\n'+support.block(source,'    static bool CompareRetained(').replace(
            '#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)', '#if 1')
        header='\n#include "'+(ROOT/'src/executor/ps5_desktop/gen5_gpu_content_proof.h').as_posix()+'"\n'
        header+='\n#include "'+(ROOT/'src/executor/ps5_desktop/gen5_captured_snapshot_content_proof.h').as_posix()+'"\n'
        self.execute(immutable.PREAMBLE+header+r'''
#include <mutex>
constexpr unsigned LSX4_PS5_GUEST_READ=1;
struct Mapping{};bool admitted=true;Mapping mapping;
struct Registry{Mapping* Find(uint64_t,size_t,unsigned){return admitted?&mapping:nullptr;}};
struct {std::mutex mutex;Registry mappings;}g_runtime;
Watch g_ps5_immutable_pages;
struct FixtureCoordinator {
 struct Gate{} gate;
 struct Ticket {Gate* gate{};uint64_t version{};explicit operator bool()const{return gate;}};
 bool readable=true,overlap=true;uint64_t version=1;
 bool CurrentGpuVersionOverlaps(uint64_t,size_t)const{return overlap;}
 bool IsCpuReadableContent(Ticket t,uint64_t a,size_t n)const{return readable&&t.gate==&gate&&t.version==version&&a==base&&n==4096;}
 Ticket FindCpuReadableContent(uint64_t a,size_t n){return IsCpuReadableContent({&gate,version},a,n)?Ticket{&gate,version}:Ticket{};}
}g_ps5_gpu_outputs;
Gen5GpuContentProofStatistics g_ps5_gpu_content_proof_stats;
Gen5CapturedSnapshotStatistics g_ps5_captured_snapshot_stats;
bool Ps5CapturedSnapshotProofSelected(){return false;}
namespace Lsx4::Ps5Desktop {bool Ps5ClaudeHotPathSelected(){return true;}}
struct Capture{bool selected=false;std::array<uint8_t,4096> bytes{};
 std::optional<bool>CompareCaptured(uint64_t,std::span<const uint8_t>,Gen5MemoryContentProof&){return std::nullopt;}
 std::span<const uint8_t> CapturedBytes(uint64_t,size_t n){return selected?std::span<const uint8_t>{bytes.data(),n}:std::span<const uint8_t>{};}};
Capture* g_active_submit_resource_snapshot=nullptr;
struct GpuGuestMemoryContext {
 bool owned=true;static inline std::mutex copy_mutex_;
 struct CopyLease{CopyLease(std::unique_lock<std::mutex>&,bool){}};
 static bool CopyLeaseEnabled(){return false;}
 static bool ShaderDependencyBatchSelected(){return false;}
 static bool FreshUploadFlowSelected(){return false;}
 bool Owns(const Mapping*m){return m&&owned;}
 static bool Compare(void*,uint64_t a,std::span<const uint8_t>b){return admitted&&!memcmp((void*)a,b.data(),b.size());}
'''+body+r'''
};
int main(){Model model;start(g_ps5_immutable_pages,model);views(g_ps5_immutable_pages);
 GpuGuestMemoryContext context;Gen5MemoryContentProof proof;
 assert(context.CompareRetained(&context,base,expected(),proof));assert(proof.gpu_gate);
 assert(context.CompareRetained(&context,base,expected(),proof));assert(g_ps5_gpu_content_proof_stats.hits==1);
 admitted=false;assert(!context.CompareRetained(&context,base,expected(),proof));admitted=true;
 context.owned=false;assert(!context.CompareRetained(&context,base,expected(),proof));context.owned=true;
 Capture capture;capture.selected=true;capture.bytes[3]=1;g_active_submit_resource_snapshot=&capture;
 assert(!context.CompareRetained(&context,base,expected(),proof));assert(!proof.gpu_gate&&!proof.session);
 g_active_submit_resource_snapshot=nullptr;g_ps5_gpu_outputs.readable=false;data[3]=1;
 assert(!context.CompareRetained(&context,base,expected(),proof));assert(!proof.gpu_gate);
 data[3]=0;g_ps5_gpu_outputs.overlap=false;
 assert(context.CompareRetained(&context,base,expected(),proof));assert(proof.session&&!proof.gpu_gate);
 assert(g_ps5_immutable_pages.Disable());
}
''')

if __name__=='__main__':unittest.main()
