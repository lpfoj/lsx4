"""The legacy sprite route must identify code, never relocated addresses."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class CpuShaderIdentityExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_full_content_bounds_relocation_and_reuse(self):
        header = (ROOT/'src/executor/ps5_desktop/agc_cpu_shader_identity.h').read_text()
        header = header.replace('"common/content_fingerprint.h"',
            '"'+(ROOT/'funnel-arm/src/common/content_fingerprint.h').as_posix()+'"')
        self.execute(header + r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main() {
 std::array<std::uint8_t,4096> memory{};
 auto put=[&](size_t at,auto value){std::memcpy(memory.data()+at,&value,sizeof(value));};
 constexpr uint64_t h=128,c=512,relocated=2048;
 put(h,uint32_t{0x34333231});put(h+4,uint32_t{0x18});
 put(h+0x44,uint32_t{176});memory[h+0x5a]=1;
 for(size_t i=0;i<176;++i)memory[c+i]=uint8_t(i*7);
 auto bytes=std::span<const uint8_t>{memory.data()+c,176};
 std::array signatures{AgcCpuShaderSignature{176,
   Common::FingerprintBytes(bytes,Common::FingerprintDomain::GuestCode),
   Common::FingerprintBytes(bytes,Common::FingerprintDomain::RenderWaveWords),
   AgcCpuShaderKind::Sprite}};
 bool deny=false; unsigned reads=0;
 auto read=[&](uint64_t at,void* dst,size_t count){
   ++reads;if(deny || at>memory.size() || count>memory.size()-at)return false;
   std::memcpy(dst,memory.data()+at,count);return true;};
 assert(ResolveAgcCpuShaderKind(h,c,read,signatures)==AgcCpuShaderKind::Sprite);
 std::memcpy(memory.data()+relocated,memory.data()+c,176);
 assert(ResolveAgcCpuShaderKind(h,relocated,read,signatures)==AgcCpuShaderKind::Sprite);
 // Same address and length, mutated last byte: no stale identity/cache hit.
 memory[c+175]^=1;
 assert(ResolveAgcCpuShaderKind(h,c,read,signatures)==AgcCpuShaderKind::Unknown);
 memory[c+175]^=1;
 signatures[0].second_hash^=1;
 assert(ResolveAgcCpuShaderKind(h,c,read,signatures)==AgcCpuShaderKind::Unknown);
 signatures[0].second_hash^=1;
 deny=true;assert(ResolveAgcCpuShaderKind(h,c,read,signatures)==AgcCpuShaderKind::Unknown);
 deny=false;reads=0;
 assert(ResolveAgcCpuShaderKind(UINT64_MAX,c,read,signatures)==AgcCpuShaderKind::Unknown);
 assert(reads==0);
 assert(ResolveAgcCpuShaderKind(h,UINT64_MAX,read,signatures)==AgcCpuShaderKind::Unknown);
 put(h+0x44,uint32_t{175});reads=0;
 assert(ResolveAgcCpuShaderKind(h,c,read,signatures)==AgcCpuShaderKind::Unknown);
 assert(reads==1);put(h+0x44,uint32_t{176});
 memory[h+0x5a]=2;
 assert(ResolveAgcCpuShaderKind(h,c,read,signatures)==AgcCpuShaderKind::Unknown);
 memory[h+0x5a]=1;put(h+4,uint32_t{0x19});
 assert(ResolveAgcCpuShaderKind(h,c,read,signatures)==AgcCpuShaderKind::Unknown);
 put(h+4,uint32_t{0x18});put(h,uint32_t{0});
 assert(ResolveAgcCpuShaderKind(h,c,read,signatures)==AgcCpuShaderKind::Unknown);
}
''')

    def test_runtime_uses_semantics_only_on_legacy_route(self):
        text = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        for suffix in ('UINT32_C(0xf13)', 'UINT32_C(0x311)', 'UINT32_C(0x459)'):
            self.assertNotIn(suffix,text)
        block = execution.block(text, '            if (!UseFullGen5Graphics()) {\n                const auto shader_address')
        self.assertIn('ResolveAgcCpuShaderKind(',block)
        self.assertIn('TryReadGuestBytes',block)
        self.assertNotIn('Insert(',block)


if __name__ == '__main__':
    unittest.main()
