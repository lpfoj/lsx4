"""Address-less shader event completion is distinct from canonical publication."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests.test_ps5_early_draw_submission_adapter_execution import EarlyDrawSubmissionAdapter

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / 'src/executor/ps5_desktop/agc_pipeline_event.h'
RUNTIME = ROOT / 'src/executor/ps5_desktop/runtime_api.cpp'
BASE_RUNTIME = Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-codex-aaa-builds-20261014/sons-direct-resident-20261017/runtime_api.cpp')


class PipelineEventRetirement(unittest.TestCase):
    execute = EarlyDrawSubmissionAdapter.execute

    def test_exact_packet_only_no_address_timestamp_cache_or_reserved_form(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+HEADER.as_posix()+'"\n'+r'''
#include <array>
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 unsigned calls=0;auto retire=[&]{++calls;return true;};
 for(unsigned v=0;v<65536;++v){
  std::array<unsigned,2> p{0xc0004600u,v};bool eligible=v==7||v==15||v==16;
  assert(IsAgcPipelineOnlyEvent(p)==eligible);auto before=calls;
  assert(ExecuteAgcPipelineOnlyEvent(true,true,p,retire)==(eligible?
    AgcPipelineEventResult::Retired:AgcPipelineEventResult::LegacyPublication));
  assert(calls==before+eligible);
 }
 for(auto event:{7u,15u,16u}){
  std::array<unsigned,2> p{0xc0004600u,event};
  for(unsigned bit=0;bit<32;++bit){auto bad=p;bad[0]^=1u<<bit;assert(!IsAgcPipelineOnlyEvent(bad));}
  for(unsigned bit=6;bit<32;++bit){auto bad=p;bad[1]|=1u<<bit;assert(!IsAgcPipelineOnlyEvent(bad));}
  auto before=calls;
  assert(ExecuteAgcPipelineOnlyEvent(false,true,p,retire)==AgcPipelineEventResult::LegacyPublication);
  assert(ExecuteAgcPipelineOnlyEvent(true,false,p,retire)==AgcPipelineEventResult::LegacyPublication);
  assert(calls==before);
  assert(ExecuteAgcPipelineOnlyEvent(true,true,p,[]{return false;})==AgcPipelineEventResult::Failed);
 }
 std::array<unsigned,4> addressed{0xc0024600u,0x138u,0x1000u,1u};
 for(unsigned n=0;n<=4;++n)assert(!IsAgcPipelineOnlyEvent(std::span<const unsigned>(addressed).first(n)));
}
''', preamble='')

    def test_actual_drain_keeps_attachment_owners_and_publishes_later(self):
        adapter=EarlyDrawSubmissionAdapter();text=adapter.source()
        body=support.block(text,'bool RetireVulkanGen5PipelineEventLocked(')
        self.execute(adapter.fixture(text)+body+adapter.setup()+r'''
int main(){
 for(bool early:{false,true})for(unsigned count:{1u,2u,4u,7u}){
  Presenter p;setup(p);targets_committed=true;p.early_deferred_submit_diagnostic=early;
  const auto color=g_pending_colors.slots[0].image,depth=g_pending_colors.depth_image.image;
  for(unsigned i=0;i<count;++i){enqueue(p,200+i);kick(p);}expected_live_owners=count;
  // Fully accepted prefixes retire through a real queue-idle result, whereas
  // a remaining tail supplies its own completion fence. Account for both
  // this event and the later single-draw publication without faking retirement.
  drain_results={VK_SUCCESS,VK_SUCCESS};
  assert(RetireVulkanGen5PipelineEventLocked(p));
  assert(!inflight&&busy_ids.empty()&&!owners&&p.deferred_draws.empty());
  assert(g_pending_colors.active&&g_pending_colors.dirty&&!g_pending_colors.stale);
  assert(g_pending_colors.slots[0].image==color&&g_pending_colors.depth_image.image==depth);
  assert(!write_count&&!htile_count&&!g_pending_colors.publishes);
  assert(g_pending_colors.depth_publish[0]&&g_pending_colors.depth_publish[1]);
  auto completed=submits;assert(RetireVulkanGen5PipelineEventLocked(p)&&submits==completed);
  // The next draw targets the SAME image after the event. Final publication
  // includes its bytes, not an earlier CPU snapshot or just the pre-event draw.
  enqueue(p,210);kick(p);expected_live_owners=1;
  bool witness=false;assert(PublishGen5PendingColorsLocked(p,read,write,nullptr,&witness)&&witness);
  check_published();assert(!owners&&accepted_ids.size()==count+2);
 }
}
''', preamble='')

    def test_failure_is_not_completion_or_guest_publication(self):
        adapter=EarlyDrawSubmissionAdapter();text=adapter.source()
        body=support.block(text,'bool RetireVulkanGen5PipelineEventLocked(')
        self.execute(adapter.fixture(text)+body+adapter.setup()+r'''
int main(){
 for(bool early:{false,true}){
  Presenter p;setup(p);targets_committed=true;p.early_deferred_submit_diagnostic=early;
  enqueue(p,200);kick(p);enqueue(p,201);
  fail_submit_at=submit_attempts+1;expected_live_owners=2;drain_results={VK_SUCCESS};
  assert(!RetireVulkanGen5PipelineEventLocked(p));
  assert(!inflight&&busy_ids.empty()&&!owners);
  assert(g_pending_colors.active&&g_pending_colors.dirty);
  assert(!write_count&&!htile_count&&!g_pending_colors.publishes);
 }
 for(unsigned condition=0;condition<3;++condition){
  Presenter p;setup(p);
  if(condition==0)p.permanently_failed=true;
  if(condition==1)p.device=VK_NULL_HANDLE;
  if(condition==2)p.queue=VK_NULL_HANDLE;
  assert(!RetireVulkanGen5PipelineEventLocked(p)&&!submits&&!write_count);
 }
}
''', preamble='')

    def test_runtime_scope_and_ps4_tokens_unchanged(self):
        text=RUNTIME.read_text()
        self.assertIn('Ps5TitleScopedDiagnosticEnabled("diag-ps5-pipeline-event-retirement-scoped")',text)
        body=support.block(text,'bool TryAgcDriverSubmitDcb(')
        self.assertIn('opcode == AgcItEventWrite && length == 2u',body)
        event=body[body.index('bool pipeline_only_retired{};'):body.index('const auto packet_address =',body.index('bool pipeline_only_retired{};'))]
        self.assertIn('event_result == Lsx4::Ps5Desktop::AgcPipelineEventResult::Failed',event)
        self.assertIn('submit_trace.Fail(__LINE__, offset);',event)
        self.assertLess(event.index('return true;'),event.index('if (!pipeline_only_retired)'))
        self.assertIn('FlushDeferredGen5Colors();',event)


        compiler,env,msvc=support.compiler_command();tokens=[]
        with tempfile.TemporaryDirectory(prefix='lsx4-pipeline-event-ps4-') as directory:
            cpp=Path(directory)/'compare.cpp'
            for path in (BASE_RUNTIME,RUNTIME):
                source=re.sub(r'^\s*#include[^\n]*','',path.read_text(),flags=re.M)
                cpp.write_text('#define __ANDROID__ 1\n'+source.replace('__LINE__','TEST_SOURCE_LINE'))
                args=['/EP',str(cpp)] if msvc else ['-E','-P',str(cpp)]
                result=subprocess.run(compiler+args,cwd=directory,env=env,capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                tokens.append(re.findall(r'\w+|[^\s]',result.stdout))
        self.assertEqual(tokens[0],tokens[1])


if __name__ == '__main__':
    unittest.main()
