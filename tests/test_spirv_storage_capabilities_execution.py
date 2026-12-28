"""Narrow SSBO capabilities must not require unsupported narrow UBO features."""
from pathlib import Path
import unittest
from test_exact_snapshot_retry_execution import ExactSnapshotRetry, block

ROOT=Path(__file__).resolve().parents[1]

class StorageCapabilities(unittest.TestCase):
    execute=ExactSnapshotRetry.execute

    def test_actual_production_capability_selection(self):
        text=(ROOT/'funnel-arm/src/shader_recompiler/backend/spirv/emit_spirv.cpp').read_text()
        start=text.index('    if (profile.support_int8)',text.index('void SetupCapabilities'))
        end=text.index('    if (info.uses_fp16)',start)
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <set>
namespace spv { enum class Capability { Int8,Int16,Int64,
 StorageBuffer8BitAccess,StorageBuffer16BitAccess,
 UniformAndStorageBuffer8BitAccess,UniformAndStorageBuffer16BitAccess }; }
struct Profile { bool support_int8,support_int16,support_int64; uint32_t supported_spirv; };
struct Context { std::set<spv::Capability> caps; void AddCapability(spv::Capability c){caps.insert(c);} };
Context apply(Profile profile) { Context ctx;
''' + text[start:end] + r'''
return ctx;
}
int main() {
 using C=spv::Capability;
 for(unsigned mask=0;mask<8;++mask) for(uint32_t version:{0x10300u,0x10500u,0x10600u}) {
  Profile p{bool(mask&1),bool(mask&2),bool(mask&4),version}; auto c=apply(p);
  assert(c.caps.contains(C::Int8)==p.support_int8);
  assert(c.caps.contains(C::Int16)==p.support_int16);
  assert(c.caps.contains(C::Int64)==p.support_int64);
  assert(c.caps.contains(C::StorageBuffer8BitAccess)==(p.support_int8 && version>=0x10500));
  assert(c.caps.contains(C::StorageBuffer16BitAccess)==p.support_int16);
  assert(!c.caps.contains(C::UniformAndStorageBuffer8BitAccess));
  assert(!c.caps.contains(C::UniformAndStorageBuffer16BitAccess));
 }
}
''')

    def test_all_buffers_use_storage_and_old_cache_cannot_bypass(self):
        resource=(ROOT/'funnel-arm/src/shader_recompiler/resource.h').read_text()
        self.assertIn('return true;',block(resource,'bool IsStorage('))
        emit=(ROOT/'funnel-arm/src/shader_recompiler/backend/spirv/spirv_emit_context.cpp').read_text()
        self.assertIn('const bool is_storage = desc.IsStorage(buf_sharp);',emit)
        storage=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_serialization.cpp').read_text()
        self.assertIn('ShaderBinaryVersion = 45u;',storage)
        self.assertIn('AppendIdentityInteger(identity, Serialization::ShaderBinaryVersion)',storage)
