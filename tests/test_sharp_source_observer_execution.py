from pathlib import Path
import unittest
from tests.test_exact_snapshot_retry_execution import ExactSnapshotRetry

ROOT = Path(__file__).resolve().parents[1]

class SharpSourceObserver(unittest.TestCase):
    execute = ExactSnapshotRetry.execute

    def test_contiguous_nested_source_and_rejected_recipes(self):
        self.execute(r'''
#include <cassert>
#include <vector>
#include "HEADER"
struct Node { int parent; unsigned ptr_off_dw; };
struct Copy { unsigned node, src_off_dw, dst_off_dw; };
int main() {
    using O = Shader::SharpSourceObservation;
    std::array<unsigned,16> ud{};
    ud[0]=0x1000;
    std::vector<Node> nodes{{-1,0},{0,4}};
    std::vector<Copy> copies;
    for(unsigned i=0;i<8;++i) copies.push_back({1,8+i,32+i});
    unsigned calls=0;
    bool fail=false, unstable=false;
    auto reader=[&](uint64_t address,void* dest,uint64_t size) {
        ++calls;
        if(fail) return false;
        if(address==0x1010 && size==8) {
            uint64_t pointer=0x2000; std::memcpy(dest,&pointer,8); return true;
        }
        assert(address==0x2020 && size==32);
        std::array<unsigned,8> words{1,2,3,4,5,6,7,8};
        if(unstable && calls%3==0) words[0]=9;
        std::memcpy(dest,words.data(),32); return true;
    };
    auto observe=[&] { return Shader::ObserveSharpSource(32,ud,nodes,copies,reader); };
    auto value=observe();
    assert(value.status==O::Readable && value.address==0x2020 && value.words[7]==8 && calls==3);
    unstable=true; calls=0; assert(observe().status==O::Unstable);
    unstable=false; fail=true; calls=0; assert(observe().status==O::ReadFailed && calls==1);
    fail=false; calls=0; copies.pop_back();
    assert(observe().status==O::Unsupported && calls==0);
    copies.push_back({1,15,39});
    copies[0].node=0; assert(observe().status==O::Unsupported && calls==0);
    copies[0].node=1; copies[0].src_off_dw=~0u;
    assert(observe().status==O::Unsupported && calls==0);
    copies[0].src_off_dw=8; nodes[1].parent=1;
    assert(observe().status==O::Unsupported && calls==0);
    nodes[1].parent=0; nodes[0].ptr_off_dw=15;
    assert(observe().status==O::Unsupported && calls==0);
    nodes[0].ptr_off_dw=0; ud[0]=~0u; ud[1]=0xffff;
    assert(observe().status==O::ReadFailed && calls==0);
    ud[0]=0x1000; ud[1]=0;
    // Inline values make no memory request and are never substituted in binding.
    auto direct=Shader::ObserveSharpSource(0,ud,nodes,copies,reader);
    assert(direct.status==O::Inline && direct.words[0]==0x1000 && calls==0);
    // Last writer semantics, bounded topology and no reads on over-budget recipes.
    copies.insert(copies.begin(),{0,500,32});
    assert(observe().status==O::Readable);
    copies.resize(4097); calls=0;
    assert(observe().status==O::Unsupported && calls==0);
    copies.clear(); nodes.clear();
    for(unsigned i=0;i<17;++i) nodes.push_back({int(i)-1,0});
    for(unsigned i=0;i<8;++i) copies.push_back({16,i,32+i});
    assert(observe().status==O::Unsupported && calls==0);
}
'''.replace('HEADER', (ROOT/'funnel-arm/src/shader_recompiler/sharp_source_observer.h').as_posix()))

    def test_observation_is_gated_readonly_and_file_bounded(self):
        text=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp').read_text()
        part=text[text.index('// Capture the original descriptor alongside'):]
        part=part[:part.index('if (texture_cache.ExecutorGpuContentProbeEnabled()')]
        self.assertIn('ExecutorGpuSampledBlockProbeEnabled()', part)
        self.assertIn('sampled_sharp_count < sampled_sharp_uids.size()', part)
        self.assertIn('memory->TryCopyBackingMemory(guard, address, dest, size)', part)
        self.assertIn('sourceStatus=%u source=0x%llx sourceEqual=%u', part)
        self.assertNotIn('RefreshFlatBuf', part)
        self.assertNotIn('WriteMemory', part)
        self.assertNotIn('tsharp =', part)

if __name__=='__main__': unittest.main()
