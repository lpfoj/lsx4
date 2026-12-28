"""Run production AVC resource-query and layout contracts without FFmpeg/device."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'funnel-arm/src/core/libraries/videodec/videodec.cpp'
HEADER = SOURCE.with_suffix('.h')

class VideodecResourceExecution(unittest.TestCase):
    def test_query_and_abi(self):
        text = SOURCE.read_text()
        helpers = text[text.index('constexpr s32 Error('):text.index('struct Metadata')]
        header = HEADER.read_text().split('namespace Core::Loader', 1)[1]
        code = '''#include <cstdint>
#include <cstring>
using u8=uint8_t;using u16=uint16_t;using u32=uint32_t;using s32=int32_t;using u64=uint64_t;
namespace Core::Loader''' + header + '\nnamespace Libraries::Videodec {\n' + helpers + '''
}
int main(){using namespace Libraries::Videodec;
 Config c{sizeof(Config),0,100,42,1920,1088,4,0};Resource r{sizeof(Resource)};
 if(Query(&c,&r)||r.frameBufferAlignment!=256||r.maxFrameBufferSize>4194304||r.maxFrameBufferSize<3133440)return 1;
 if(!r.cpuMemorySize||!r.cpuGpuMemorySize||r.pCpuMemory||r.pCpuGpuMemory)return 2;
 const auto valid=r;
 c.codecType=1;if(!Query(&c,&r)||memcmp(&r,&valid,sizeof(r)))return 3;c.codecType=0;
 for(int bad:{-1,0,4097,2147483647}){c.maxFrameWidth=bad;if(!Query(&c,&r)||memcmp(&r,&valid,sizeof(r)))return 4;}
 c.maxFrameWidth=1920;c.maxDpbFrameCount=17;if(!Query(&c,&r))return 5;
 // GoW III's actual AVC config requests automatic DPB with signed -1.
 // Both automatic forms must retain the old eight-surface resource policy.
 for(int automatic:{-1,0}) {
   c.maxDpbFrameCount=automatic;
   if(Query(&c,&r))return 9;
   const auto automatic_resource=r;
   c.maxDpbFrameCount=8;
   if(Query(&c,&r)||memcmp(&r,&automatic_resource,sizeof(r)))return 10;
 }
 for(int bad:{-2147483647-1,-2,17,2147483647}) {
   c.maxDpbFrameCount=bad; const auto before=r;
   if(!Query(&c,&r)||memcmp(&r,&before,sizeof(r)))return 11;
 }
 // Every supported explicit positive count preserves the original formula.
 for(int dpb=1;dpb<=16;++dpb) {
   c.maxDpbFrameCount=dpb;
   if(Query(&c,&r)||r.cpuGpuMemorySize!=r.maxFrameBufferSize*(dpb+2)+(8ULL<<20))return 12;
 }
 c.maxDpbFrameCount=4;c.thisSize=0;if(!Query(&c,&r))return 6;
 if(!Query(nullptr,&r)||!Query(&c,nullptr))return 7;
 Layout l{};if(!GetLayout(65,33,l)||l.pitch!=128||l.height!=48||l.bytes!=9216)return 8;
 return 0;
}
'''
        code = '#include <initializer_list>\n' + code
        cc, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='videodec-query-') as tmp:
            root = Path(tmp); src = root/'query.cpp'; exe = root/('query.exe' if os.name == 'nt' else 'query')
            src.write_text(code)
            cmd = cc+[str(src), '/Fe:'+str(exe)] if msvc else cc+[str(src), '-o', str(exe)]
            build = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(build.returncode, 0, build.stdout+build.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
            self.assertEqual(run.returncode, 0, run.stdout+run.stderr)

    def test_decode_lifetime_boundaries(self):
        text = SOURCE.read_text()
        for expected in ('av_new_packet(packet', 'AV_CODEC_FLAG_COPY_OPAQUE',
                         'av_buffer_alloc(sizeof(Metadata))', 'decoder->closed = true',
                         'decoder->ready.clear(); decoder->draining = false',
                         'decoder->draining = true', 'IsValidMapping(address, layout.bytes)',
                         'PrepareBulkGuestWrite(address, layout.bytes)',
                         'LeaveBulkGuestWrite(address, layout.bytes)',
                         'LIB_FUNCTION("leCAscipfFY"', 'LIB_FUNCTION("q0W5GJMovMs"'):
            self.assertIn(expected, text)
        self.assertNotIn('CUSA00556', text)

if __name__ == '__main__':
    unittest.main()
