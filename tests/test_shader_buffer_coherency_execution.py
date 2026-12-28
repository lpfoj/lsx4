"""Execute guest V# decoding, coherency policy, SPIR-V decoration and cache key."""
from pathlib import Path
import re
import unittest
from test_exact_snapshot_retry_execution import ExactSnapshotRetry, block

ROOT = Path(__file__).resolve().parents[1]

class BufferCoherency(unittest.TestCase):
    execute = ExactSnapshotRetry.execute

    def test_descriptor_layout_and_policy(self):
        resource = (ROOT/'funnel-arm/src/video_core/amdgpu/resource.h').read_text()
        layout = resource[resource.index('struct Buffer {'):resource.index('    static constexpr Buffer Null()')]
        helper = block((ROOT/'funnel-arm/src/shader_recompiler/resource.h').read_text(), '    bool IsCoherent(')
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <cstring>
#include <initializer_list>
using u64=uint64_t; using u32=uint32_t;
namespace AmdGpu {
''' + layout + r'''}; }
enum class BufferType {Guest, SharedMemory};
struct Resource { bool is_written; BufferType buffer_type;
''' + helper + r'''
};
int main() {
 static_assert(sizeof(AmdGpu::Buffer)==16);
 for (u32 mtype=0;mtype<8;mtype++) {
  // Preserve all neighboring descriptor fields, including reserved VA bits.
  u32 words[4]={0x12345678,0xa55a0a12,4096,0x85ffffffu | (mtype<<27)};
  AmdGpu::Buffer b{}; std::memcpy(&b,words,sizeof(b));
  assert(b.mtype==mtype && b.type==2);
  assert(b.base_address==0x1212345678ULL && b.num_records==4096);
  assert(b.dst_sel_x==7 && b.add_tid_enable==1);
  for(bool written:{false,true}) for(auto type:{BufferType::Guest,BufferType::SharedMemory}) {
   Resource r{written,type};
   assert(r.IsCoherent(b)==(written && (type==BufferType::SharedMemory || mtype==3)));
  }
 }
}
''')

    def test_production_decoration_and_specialization(self):
        source = (ROOT/'funnel-arm/src/shader_recompiler/backend/spirv/spirv_emit_context.cpp').read_text()
        start = source.index('    if (is_storage && !is_written)')
        end = source.index('    switch (buffer_type)', start)
        spec = block((ROOT/'funnel-arm/src/shader_recompiler/specialization.h').read_text(), 'struct BufferSpecialization')+';'
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <initializer_list>
#include <set>
using u32=uint32_t;
namespace spv {enum class Decoration {NonWritable,Coherent};}
namespace AmdGpu {using CompMapping=u32; using NumberConversion=u32;}
''' + spec + r'''
struct Emitter {
 std::set<spv::Decoration> decorations;
 void Decorate(int,spv::Decoration d){decorations.insert(d);}
 void Run(bool is_storage,bool is_written,bool is_coherent){int id=1;
''' + source[start:end] + r'''
 }
};
int main(){
 for(bool storage:{false,true}) for(bool written:{false,true}) for(bool coherent:{false,true}) {
  Emitter e; e.Run(storage,written,coherent);
  assert(e.decorations.contains(spv::Decoration::NonWritable)==(storage&&!written));
  assert(e.decorations.contains(spv::Decoration::Coherent)==(storage&&written&&coherent));
 }
 BufferSpecialization a{}, b{};
 assert(a==b); b.is_coherent=1; assert(!(a==b));
 a.is_coherent=1; assert(a==b); b.stride=16; assert(!(a==b));
}
''')
        definitions = block(source, 'void EmitContext::DefineBuffers()')
        self.assertEqual(definitions.count('DefineBuffer(is_storage, desc.is_written, is_coherent,'),5)
        self.assertIn('const bool is_coherent = desc.IsCoherent(buf_sharp);', definitions)
        specialization=(ROOT/'funnel-arm/src/shader_recompiler/specialization.h').read_text()
        self.assertIn('spec.is_coherent = desc.IsCoherent(sharp);',specialization)
        cache=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_serialization.cpp').read_text()
        version = re.search(r'ShaderBinaryVersion\s*=\s*(\d+)u;', cache)
        self.assertIsNotNone(version)


        self.assertGreaterEqual(int(version.group(1)), 36)
        self.assertIn('spec.Write(buffers);',cache)
        self.assertIn('spec.Read(buffers);',cache)

if __name__ == '__main__':
    unittest.main()
