"""Execute production dynamic-state replay across an initially empty cache.

Vivo VVL reported zero-count viewport/scissor commands before the first guest
viewport was installed. The recorder enforces the actual API precondition and
checks that normal single/multiple viewports still replay without lost updates.
"""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as fixture

ROOT = Path(__file__).resolve().parents[1]
VK = ROOT/'funnel-arm/src/video_core/renderer_vulkan'


class EmptyDynamicState(unittest.TestCase):
    execute = fixture.ExactSnapshotRetry.execute

    def test_actual_empty_replay_then_populated_state_on_both_routes(self):
        source = (VK/'vk_scheduler.cpp').read_text()
        start = source.index('void DynamicState::Commit(')
        end = source.index('    if (dirty_state.depth_test_enabled)',start)
        commit = source[start:end] + '}\n'
        header = (VK/'vk_scheduler.h').read_text()
        setters = '\n'.join(fixture.block(header, signature) for signature in (
            '    void SetViewports(', '    void SetScissors('))
        self.execute(r'''
#include <algorithm>
#include <cassert>
#include <initializer_list>
#include <vector>
using Viewports=std::vector<int>;using Scissors=std::vector<int>;
namespace vk {
struct CommandBuffer {
 mutable unsigned viewportCalls=0,scissorCalls=0,legacyCalls=0,countCalls=0;
 mutable std::vector<int> lastViewports,lastScissors;
 void setViewport(unsigned first,const Viewports& v)const{
  assert(first==0&&!v.empty());++viewportCalls;++legacyCalls;lastViewports=v;}
 void setScissor(unsigned first,const Scissors& v)const{
  assert(first==0&&!v.empty());++scissorCalls;++legacyCalls;lastScissors=v;}
 void setViewportWithCount(const Viewports& v)const{
  assert(!v.empty());++viewportCalls;++countCalls;lastViewports=v;}
 void setScissorWithCount(const Scissors& v)const{
  assert(!v.empty());++scissorCalls;++countCalls;lastScissors=v;}
};}
struct Instance {bool legacy;bool UseLegacyRenderPass()const{return legacy;}};
struct DynamicState {
 struct {bool viewports=true,scissors=true;}dirty_state;
 Viewports viewports;Scissors scissors;
 void Commit(const Instance&,const vk::CommandBuffer&);
 void Invalidate(){dirty_state={true,true};}
''' + setters + r'''
};
''' + commit + r'''
int main(){
 for(bool legacy:{false,true}){
  Instance instance{legacy};vk::CommandBuffer commands;DynamicState state;
  // Secondary uploads can request replay before any guest viewport exists.
  state.Commit(instance,commands);state.Commit(instance,commands);
  assert(commands.viewportCalls==0&&commands.scissorCalls==0);
  assert(state.dirty_state.viewports&&state.dirty_state.scissors);
  // Independent arrival must neither lose an update nor emit an empty peer.
  state.SetViewports({11});state.Commit(instance,commands);
  assert(commands.viewportCalls==1&&commands.scissorCalls==0);
  assert(commands.lastViewports==Viewports{11});
  state.SetScissors({21});state.Commit(instance,commands);
  assert(commands.viewportCalls==1&&commands.scissorCalls==1);
  assert(commands.lastScissors==Scissors{21});
  state.Commit(instance,commands);
  assert(commands.viewportCalls==1&&commands.scissorCalls==1);
  state.Invalidate();state.Commit(instance,commands);
  assert(commands.viewportCalls==2&&commands.scissorCalls==2);
  state.SetViewports({31,32,33});state.SetScissors({41,42,43});
  state.Commit(instance,commands);
  assert(commands.viewportCalls==3&&commands.scissorCalls==3);
  assert((commands.lastViewports==Viewports{31,32,33}));
  assert((commands.lastScissors==Scissors{41,42,43}));
  state.SetViewports({31,32,33});state.SetScissors({41,42,43});
  state.Commit(instance,commands);
  assert(commands.viewportCalls==3&&commands.scissorCalls==3);
  assert(commands.legacyCalls==(legacy?6u:0u));
  assert(commands.countCalls==(legacy?0u:6u));
 }
}
''')


if __name__ == '__main__':
    unittest.main()
