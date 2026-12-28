"""Actual bounded process-local AV evidence: no media or execution control."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
ROOT=Path(__file__).resolve().parents[1]
class AvProvenance(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_bound_identity_append_and_refuse_overwrite(self):
        header=(ROOT/'src/executor/ps5_desktop/avplayer_provenance.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <thread>
#include <vector>
using namespace Lsx4::Ps5Desktop::AvPlayer;
int main(){
 std::filesystem::create_directory("test-probe");
 {BoundedProvenance off({},1);off.Append("video-frame",1,0);}
 assert(!std::filesystem::exists("ps5-av-probes"));
 {BoundedProvenance probe("test-probe",123);
  probe.Append("video-frame\nforged",1,0);probe.Append(std::string(81,'x'),1,0);
  std::vector<std::thread> workers;
  for(unsigned i=0;i<4;++i)workers.emplace_back([&]{for(unsigned j=0;j<700;++j)probe.Append("video-frame",j,10);});
  for(auto& w:workers)w.join();}
 std::ifstream in("test-probe/ps5-av-probes/123/events.log");
 unsigned n=0;std::string line,original;
 while(std::getline(in,line)){assert(line.starts_with("pid=123 t="));
  assert(line.find(" video-frame a=")!=std::string::npos);assert(line.ends_with(" b=10"));
  original+=line+'\n';++n;}assert(n==2048);
 {BoundedProvenance same("test-probe",123);same.Append("close",1,0);}
 std::ifstream after("test-probe/ps5-av-probes/123/events.log");
 const std::string bytes((std::istreambuf_iterator<char>(after)),{});assert(bytes==original);
}
''')
    def test_only_before_threads_and_observer_no_guest_mutation(self):
        provider=(ROOT/'src/executor/ps5_desktop/avplayer_provider.cpp').read_text()
        configure=execution.block(provider,'void ConfigureDiagnostics(')
        self.assertIn('diag-ps5-stage-timing',configure)
        self.assertIn('getpid()',configure)
        trace=execution.block(provider,'void Trace(')
        self.assertIn('provenance->Append(what,a,b)',trace)
        for forbidden in ('access.call','access.write','sleep','playing =','paused ='):
            self.assertNotIn(forbidden,trace)
        runtime=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        initialize=execution.block(runtime,'extern "C" int executor_lsx4_ps5_runtime_initialize(')
        self.assertIn('AvPlayer::ConfigureDiagnostics(artifact_root.string())',initialize)
if __name__=='__main__':unittest.main()
