"""Execute the diagnostic-only PS5 graphics opt-in, including default/latching."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5GraphicsOptin(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_native_metadata_cannot_leak_into_legacy_capture_admission(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        body = execution.block(source, 'if (!vulkan_graphics && !enable_gen5_graphics)')
        self.execute(r'''
#include <cassert>
#include <array>
unsigned calls=0;
void TryApplyAgcCpuClearOrCopy(int){++calls;}
int main(){
 for(bool vulkan_graphics:std::array{false,true})for(bool enable_gen5_graphics:std::array{false,true}){
  int diagnostic=0;calls=0;
''' + body + r'''
  assert(calls==unsigned(!vulkan_graphics&&!enable_gen5_graphics));
 }
}
''')
        self.assertNotIn('color_mode', body)

    def test_full_route_never_uses_shape_or_prior_batch_as_shader_proof(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        begin = source.index('const bool enable_gen5_graphics = UseFullGen5Graphics();')
        route = source[begin:source.index('bool vulkan_graphics{};', begin)]
        begin = source.index('cpu_render_decided = !UseFullGen5Graphics()')
        batch = source[begin:source.index(';', begin) + 1]
        self.execute(r'''
#include <algorithm>
#include <array>
#include <cassert>
bool full=false;
bool UseFullGen5Graphics(){return full;}
int main(){
 for(bool optin:{false,true})for(bool candidate:{false,true}){
  full=optin;int diagnostic=0;unsigned probes=0;
  auto is_cpu_draw_candidate=[&](int){++probes;return candidate;};
''' + route + r'''
  assert(enable_gen5_graphics==optin);
  assert(prefer_cpu_fast_path==(!optin&&candidate));
  assert(probes==(optin?0u:1u));
  std::array<int,2>diagnostic_draws{1,2};bool cpu_render_decided=true;
''' + batch + r'''
  assert(cpu_render_decided==(!optin&&candidate));
 }
}
''')
        self.assertIn('if (!prefer_cpu_fast_path &&\n                enable_gen5_graphics)', source)
        self.assertNotIn('gen5_only_shader_pairs.contains(', route)

    def test_explicit_optin_and_once_per_process_marker(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        fn = execution.block(source, 'bool UseFullGen5Graphics()')

        copies = '\n'.join(fn.replace('UseFullGen5Graphics', name) for name in
                           ('DefaultPath', 'DiagnosticPath', 'EnvironmentPath'))
        self.execute(r'''
#include <cassert>
#include <cstdio>
#include <cstring>
#include <cstdlib>
static bool marker=false;static unsigned opens=0,closes=0;static const char* env=nullptr;
namespace std {
FILE* TestFopen(const char* path,const char* mode){
 assert(strcmp(path,"/data/user/0/app.lsx4.android/files/lsx4-home/diag-ps5-full-gen5-graphics")==0);
 assert(strcmp(mode,"rb")==0);++opens;return marker?reinterpret_cast<FILE*>(1):nullptr;}
int TestFclose(FILE* file){assert(file==reinterpret_cast<FILE*>(1));++closes;return 0;}
char* TestGetenv(const char* key){assert(strcmp(key,"PS5_FULL_GEN5_GRAPHICS")==0);return const_cast<char*>(env);}
}
#define fopen TestFopen
#define fclose TestFclose
#define getenv TestGetenv
#define __ANDROID__ 1
''' + copies + r'''
#undef __ANDROID__
''' + fn.replace('UseFullGen5Graphics', 'HostPath') + r'''
int main(){
 assert(!DefaultPath()&&opens==1&&closes==0);
 marker=true;assert(!DefaultPath()&&opens==1); // no implicit mid-run enable
 assert(DiagnosticPath()&&opens==2&&closes==1);
 marker=false;assert(DiagnosticPath()&&opens==2&&closes==1);
 assert(!EnvironmentPath()&&opens==3);
 env="0";assert(!EnvironmentPath());env="true";assert(!EnvironmentPath());
 env="1";assert(EnvironmentPath()&&opens==3);
 assert(!HostPath()&&opens==3); // no filesystem or environment on host
}
''')


if __name__ == '__main__':
    unittest.main()
