"""Execute real diagnostic routing; native shader bindings remain independent."""
from pathlib import Path
import hashlib
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / 'src/executor/ps5_desktop/runtime_api.cpp'
HEADER = ROOT / 'src/executor/ps5_desktop/agc_diagnostic_texture_scan.h'
ARCHIVE = Path('F:/lsx4-astro-diagnostics-20261010/sons-native-fullscreen-r8-built-source-20261017/runtime_api.cpp')
ARCHIVE_SHA = 'c20583c9c28132f7414152f222e6f29b9bab92da1022f425a214f1039b88ee81'


class DiagnosticTextureScan(unittest.TestCase):
    def execute(self, source):
        compiler, env, msvc = support.compiler_command()
        roots = (ROOT / 'src', ROOT / 'funnel-arm/src')
        include = ['/I' + str(p) for p in roots] if msvc else [x for p in roots for x in ('-I', str(p))]
        with tempfile.TemporaryDirectory(prefix='lsx4-texture-scan-') as directory:
            cpp, exe = Path(directory) / 'test.cpp', Path(directory) / 'test.exe'
            cpp.write_text(source)
            args = [str(cpp), f'/Fe:{exe}'] if msvc else [str(cpp), '-o', str(exe)]
            result = subprocess.run(compiler + include + args, cwd=directory, env=env,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(exe)], cwd=directory, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_actual_strict_selector_capture_gates_and_policy(self):
        source = RUNTIME.read_text()
        parser = support.block(source, 'bool Ps5MarkerAppliesToTitle(').replace(
            'std::fopen(path, "rb")', 'OpenMarker(path)')
        gate = support.block(source, 'bool Ps5TitleScopedDiagnosticEnabled(')
        selector = support.block(source, 'bool Ps5NativeTextureScanOffSelected(')
        capture = support.block(source, 'bool Ps5LegacyTextureGuessCaptureRequested(').replace(
            'std::getenv(', 'GetEnv(')
        self.execute(r'''
#define __ANDROID__ 1
#define LSX4_PS5_DESKTOP_PATH 1
#include <atomic>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <map>
#include <string>
#include <string_view>
#include "HEADER"
std::atomic<bool> g_ps5_marker_title_ready{false};
std::string g_ps5_marker_title="PPSA28997",content;
bool exists=false;unsigned opens{};
FILE* OpenMarker(const char* path){
 ++opens;assert(std::string(path)=="/data/user/0/app.lsx4.android/files/lsx4-home/diag-ps5-native-texture-scan-off-scoped");
 if(!exists)return nullptr;auto* f=std::tmpfile();assert(f);
 assert(std::fwrite(content.data(),1,content.size(),f)==content.size());std::rewind(f);return f;
}
std::map<std::string,std::string> environment;
const char* GetEnv(const char* key){auto i=environment.find(key);return i==environment.end()?nullptr:i->second.c_str();}
''' .replace('HEADER', HEADER.as_posix()) + parser + '\nnamespace Lsx4::Ps5Desktop {\n' + gate + '\n}\n' + selector + '\n' + capture + r'''
int main(){
 using Lsx4::Ps5Desktop::AgcDiagnosticTextureScanPolicy;
 for(bool selected:{false,true})for(bool full:{false,true})for(bool capture:{false,true})
   assert((AgcDiagnosticTextureScanPolicy{selected,full,capture}.Omit()==(selected&&full&&!capture)));
 content="PPSA28997";assert(!Ps5NativeTextureScanOffSelected()&&!opens);
 g_ps5_marker_title_ready=true;assert(!Ps5NativeTextureScanOffSelected());
 exists=true;assert(Ps5NativeTextureScanOffSelected());
 for(auto value:{""," \t\r\n,;","PPSA289970","PPSA02929"}){
   content=value;assert(!Ps5NativeTextureScanOffSelected());
 }
 for(auto title:{"","PPSA28997_00","PPSA289970","PPSA02929","PPSA03061","PPSA21564","CUSA00785"}){
   g_ps5_marker_title=title;content=title;assert(!Ps5NativeTextureScanOffSelected());
 }
 g_ps5_marker_title="PPSA28997";content="PPSA28997";assert(Ps5NativeTextureScanOffSelected());
 assert(!Ps5LegacyTextureGuessCaptureRequested(false));assert(Ps5LegacyTextureGuessCaptureRequested(true));
 for(auto key:{"PS5_RUNTIME_DRAW_STATE_DUMP_PATH","PS5_RUNTIME_TEXTURE_DUMP_PATH",
               "PS5_RUNTIME_DCB_DUMP_PATH","PS5_RUNTIME_FRAME_DUMP_PATH"}){
   environment[key]="";assert(Ps5LegacyTextureGuessCaptureRequested(false));environment.clear();
 }
 // Generic HLE diagnostics are not a request for guessed texture metadata.
 for(auto key:{"claude-ps5-hle-trace","PS5_RUNTIME_HLE_TRACE","PS5_RUNTIME_TEXTURE_DUMP_AFTER_DRAWS"}){
   environment[key]="1";assert(!Ps5LegacyTextureGuessCaptureRequested(false));environment.clear();
 }
}
''')

    def test_ps4_whole_translation_unit_preprocessor_equivalence(self):
        if not ARCHIVE.exists():
            self.skipTest('Installed25EE source archive is host-local')
        self.assertEqual(hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(), ARCHIVE_SHA)
        compiler, env, msvc = support.compiler_command()
        results = []
        with tempfile.TemporaryDirectory(prefix='lsx4-scan-ps4-preprocess-') as directory:
            cpp = Path(directory) / 'compare.cpp'
            for path in (ARCHIVE, RUNTIME):



                text = re.sub(r'^\s*#include[^\n]*', '', path.read_text(), flags=re.M)
                text = text.replace('__LINE__', 'TEST_SOURCE_LINE')
                cpp.write_text('#define __ANDROID__ 1\n' + text)
                args = ['/EP', str(cpp)] if msvc else ['-E', '-P', str(cpp)]
                result = subprocess.run(compiler + args, cwd=directory, env=env,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                results.append(re.findall(r'\w+|[^\s]', result.stdout))
        self.assertEqual(results[0], results[1], 'PS4 preprocessed runtime changed')

    def test_actual_scanner_and_native_routing_preserve_arguments_fresh_reads_and_failure(self):
        source = RUNTIME.read_text()
        old = ARCHIVE.read_text() if ARCHIVE.exists() else source
        resolver = support.block(source, 'bool TryResolveAgcTextureDescriptor(')
        self.assertEqual(resolver, support.block(old, 'bool TryResolveAgcTextureDescriptor('))
        self.assertEqual(support.block(source, 'class GpuGuestMemoryContext'),
                         support.block(old, 'class GpuGuestMemoryContext'))
        self.assertEqual(support.block(source, 'const auto probe_graphics_stage ='),
                         support.block(old, 'const auto probe_graphics_stage ='))
        resolver = resolver.replace('std::ranges::contains(tables, address)',
            '(std::find(tables.begin(), tables.end(), address) != tables.end())')
        draw = support.block(source, 'struct AgcDiagnosticDraw {') + ';'
        start = source.index('            if (UseFullGen5Graphics()) {\n#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)\n                if (omit_diagnostic_texture_scan)')
        route = support.block(source[start:], '            if (UseFullGen5Graphics()) {')
        old_signature = '            if (UseFullGen5Graphics()) {\n                (void)TryResolveAgcTextureDescriptor('
        if old_signature in old:
            old_start = old.index(old_signature)
            old_route = support.block(old[old_start:], '            if (UseFullGen5Graphics()) {')
        else:


            old_start = old.index('            if (UseFullGen5Graphics()) {\n#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)\n                if (omit_diagnostic_texture_scan)')
            old_route = 'if (UseFullGen5Graphics()) {\n' + route.split('#else\n', 1)[1].split('#endif', 1)[0] + '\n}'


        native_start = source.index('            const auto color_metadata =', start)
        native_end = source.index('                static std::atomic<std::uint32_t>\n                    graphics_execution_logs', native_start)
        native = source[native_start:native_end] + '\n            }\n'
        old_native_start = old.index('            const auto color_metadata =', old_start)
        old_native_end = old.index('                static std::atomic<std::uint32_t>\n                    graphics_execution_logs', old_native_start)
        self.assertEqual(native, old[old_native_start:old_native_end] + '\n            }\n')
        fallback = support.block(source, '            if (!vulkan_graphics && !enable_gen5_graphics) {')
        self.assertEqual(fallback, support.block(old, '            if (!vulkan_graphics && !enable_gen5_graphics) {'))
        dcb_policy = source.split('    // DCB-local immutable policy only;', 1)[1].split('#endif', 1)[0]
        dcb_policy = '    // DCB-local immutable policy only;' + dcb_policy

        self.assertIn('cpu_render_decided = !UseFullGen5Graphics() &&', source)
        self.assertIn('cpu_capture_target != 0 &&', source)
        fixture = r'''
#define __ANDROID__ 1
#define LSX4_PS5_DESKTOP_PATH 1
#include <algorithm>
#include <cassert>
#include <cstring>
#include <map>
#include <memory>
#include <span>
#include <tuple>
#include <vector>
#include "executor/ps5_desktop/agc_diagnostic_texture_scan.h"
#include "executor/ps5_desktop/agc_preceding_target_index.h"
#include "executor/ps5_desktop/agc_cpu_shader_identity.h"
#include "executor/ps5_desktop/agc_blend_contract.h"
#include "executor/ps5_desktop/gen5_user_data.h"
#include "executor/ps5_desktop/gen5_compute_recompiler.h"
#include "executor/ps5_desktop/agc_direct_draw.h"
#include "executor/ps5_desktop/vulkan_presenter.h"
using namespace Lsx4::Ps5Desktop;
using U=std::uint64_t;
DRAW
bool full=true,readable=true,execute_ok=true,vertex_ok=true,pixel_ok=true;
bool selected_state{},capture_state{},managed_state{};
bool Ps5ManagedOptimizationEnabled(unsigned option){assert(option==1);return managed_state;}
bool Ps5NativeTextureScanOffSelected(){return selected_state;}
bool Ps5LegacyTextureGuessCaptureRequested(bool command){return command||capture_state;}
unsigned cpu_fallbacks{},native_calls{},native_reads{},scan_reads{};
AgcDiagnosticTextureScanStatistics g_ps5_diagnostic_texture_scan_stats;
std::map<U,std::vector<uint8_t>> memory;
std::vector<std::tuple<U,size_t,bool>> scanner_reads,binding_reads;
constexpr int ANDROID_LOG_INFO=4;
template<class... Args>int __android_log_print(Args...){return 0;}
bool read(U address,void* output,size_t size){
 auto i=memory.upper_bound(address);if(i==memory.begin())return false;--i;
 const U offset=address-i->first;if(offset>i->second.size()||size>i->second.size()-offset)return false;
 std::memcpy(output,i->second.data()+offset,size);return true;
}
bool TryReadGuestBytes(U address,void* output,size_t size){
 ++scan_reads;const bool ok=read(address,output,size);scanner_reads.emplace_back(address,size,ok);return ok;
}
RESOLVER
bool UseFullGen5Graphics(){return full;}
bool TryApplyAgcCpuClearOrCopy(const AgcDiagnosticDraw&){++cpu_fallbacks;return true;}
struct GpuGuestMemoryContext {
 static bool Read(void*,U address,void* output,size_t size){
   ++native_reads;const bool ok=readable&&read(address,output,size);
   binding_reads.emplace_back(address,size,ok);return ok;
 }
 static bool Write(void*,U,const void*,size_t){return execute_ok;}
 static bool Fill(void*,U,const void*,size_t,size_t){return false;}
};
std::vector<U> native_arguments;
void push_metadata(const AgcColorMetadata& m){
 for(U v:{U(m.mode),U(m.raw_control),U(m.raw_info),m.dcc_address,m.cmask_address,
   U(m.dcc),U(m.cmask),U(m.cmask_layout),U(m.full_surface),U(m.simple_surface)})native_arguments.push_back(v);
 for(auto v:m.clear_words)native_arguments.push_back(v);
}
namespace Lsx4::Ps5Desktop {
bool Ps5TitleScopedDiagnosticEnabled(const char*){return false;}
bool ExecuteVulkanGen5Graphics(std::span<const uint32_t> vs,const Gen5ComputeProgramInfo& vp,
 std::span<const uint32_t> ps,const Gen5ComputeProgramInfo& pp,const VulkanGen5GraphicsDraw& d,
 VulkanGen5ReadBytes r,VulkanGen5WriteBytes w,void* c,VulkanGen5FillBytes f){
 ++native_calls;assert(r==GpuGuestMemoryContext::Read&&w==GpuGuestMemoryContext::Write);
 assert(bool(f)==d.native_raster_domain);
 for(U v:{d.target_address,d.index_address,U(d.target_width),U(d.target_height),U(d.target_tile_mode),
   U(d.target_format),U(d.target_number_type),U(d.target_channel_order),U(d.blend_control),
   U(d.color_write_mask),U(d.primitive_type),U(d.vertex_count),U(d.instance_count),U(d.index_size),
   U(d.indexed),U(uint32_t(d.base_vertex)),U(d.native_raster_domain),d.vertex_shader_address,
   d.pixel_shader_address,U(d.target_slot)})native_arguments.push_back(v);
 for(auto v:d.viewport_registers.scale_offset)native_arguments.push_back(v);
 for(U v:{U(d.viewport_registers.transform_control),U(d.viewport_registers.clip_control),U(d.viewport_registers.complete)})native_arguments.push_back(v);
 push_metadata(d.color_metadata);for(auto v:d.blend_constants)native_arguments.push_back(std::bit_cast<uint32_t>(v));
 for(U v:{U(d.raster_domain.screen_br),U(d.raster_domain.window_offset),U(d.raster_domain.viewport_scissor),U(d.raster_domain.complete),U(d.raster_domain.depth_stencil_active)})native_arguments.push_back(v);
 for(auto v:d.raster_domain.scissors)native_arguments.push_back(v);
 for(auto v:d.depth_registers.words)native_arguments.push_back(v);
 native_arguments.push_back(d.depth_registers.present);for(auto v:d.depth_registers.reference)native_arguments.push_back(v);
 native_arguments.push_back(d.depth_registers.reference_complete);
 for(U v:{U(d.color_targets.enabled),U(d.color_targets.count),U(d.color_targets.present),U(d.color_targets.valid)})native_arguments.push_back(v);
 for(const auto& color:d.color_targets.slots){
   for(U v:{color.address,U(color.width),U(color.height),U(color.tile),U(color.format),U(color.number),U(color.order),U(color.blend),U(color.mask)})native_arguments.push_back(v);
   push_metadata(color.metadata);
 }
 for(auto v:vs)native_arguments.push_back(v);for(auto v:ps)native_arguments.push_back(v);
 // Binding authority comes from the compiled program, never guessed fields.
 // The exact callback identities and all fresh reads are captured here; the
 // actual production reader/compiler bodies are separately byte-equal above.
 bool admitted=true;uint8_t value{};
 for(const auto* p:{&vp,&pp}){
   for(const auto& b:p->buffers){native_arguments.push_back(b.guest_address);native_arguments.push_back(b.byte_count);admitted &= r(c,b.guest_address,&value,1);}
   for(const auto& b:p->images){native_arguments.push_back(b.guest_address);native_arguments.push_back(b.width);native_arguments.push_back(b.height);admitted &= r(c,b.guest_address,&value,1);}
 }
 return admitted&&execute_ok;
}
}
struct Compiled {bool ok{};std::vector<uint32_t> spirv;Gen5ComputeProgramInfo info;};
struct Outcome {std::vector<U> args;decltype(scanner_reads) scans,bindings;unsigned calls{},reads{},fallbacks{};bool omitted{},success{};};
Outcome run(bool original,bool selected,bool capture,bool native_queue,bool metadata,unsigned count,bool indexed,bool managed=false){
 scanner_reads.clear();binding_reads.clear();native_arguments.clear();native_calls=native_reads=cpu_fallbacks=scan_reads=0;
 AgcDiagnosticDraw diagnostic{};diagnostic.render_target_address=0x900000;
 diagnostic.render_target_width=128;diagnostic.render_target_height=128;diagnostic.render_target_format=10;
 diagnostic.render_target_tile_mode=27;diagnostic.render_target_number_type=2;diagnostic.render_target_channel_order=1;
 diagnostic.texture_address=0xdead0000;diagnostic.texture_width=7;diagnostic.texture_height=9;
 diagnostic.texture_format=0x111;diagnostic.texture_tile_mode=31;diagnostic.sh_ps_user_data[0]=0x100000;
 diagnostic.draw_count=count;diagnostic.index_buffer_address=0x800000;diagnostic.index_offset=3;
 diagnostic.index_size=indexed?1u:0u;diagnostic.instance_count=7;diagnostic.primitive_type=4;
 diagnostic.cx_target_mask=15;diagnostic.cx_blend0_control=0x81234567;
 selected_state=selected;capture_state=capture;managed_state=managed;
 struct {bool Enabled()const{return false;}} command_capture;
 const auto before=g_ps5_diagnostic_texture_scan_stats;
DCB_POLICY
 assert(g_ps5_diagnostic_texture_scan_stats.dcbs==before.dcbs+1);
 assert(g_ps5_diagnostic_texture_scan_stats.selected_dcbs==before.selected_dcbs+unsigned((selected||managed)&&native_queue));
 assert(g_ps5_diagnostic_texture_scan_stats.capture_dcbs==before.capture_dcbs+unsigned((selected||managed)&&native_queue&&capture));
 // Selection/capture changes after admission cannot alter this DCB's policy.
 selected_state=!selected_state;capture_state=!capture_state;
 std::vector<AgcDiagnosticDraw> diagnostic_draws;
 AgcPrecedingTargetIndex preceding_target_index;bool use_preceding_target_index=selected;
 if(original){OLD_ROUTE}else{ROUTE}
 const bool enable_gen5_graphics=UseFullGen5Graphics();
 const auto is_cpu_draw_candidate=[](const AgcDiagnosticDraw&){return false;};
 const bool prefer_cpu_fast_path=!enable_gen5_graphics&&is_cpu_draw_candidate(diagnostic);
 bool vulkan_graphics{};const bool draw_index_auto=!indexed,native_direct_draw=true;
 struct {int32_t base_vertex=-13;} native_draw;
 constexpr U vertex_address=0x700000,pixel_address=0x710000;
 std::map<uint32_t,uint32_t> cx_registers{{0x202,metadata?0x20u:0x10u},{0x8e,15},{0x206,0x43f},{0x204,0x80000}};
 for(uint32_t i=0;i<6;++i)cx_registers[0x10f+i]=0x3f800000+i;
 std::map<uint32_t,uint32_t> sh_registers;
 const auto register_value=[](const auto& m,uint32_t index){auto i=m.find(index);return i==m.end()?0u:i->second;};
 std::shared_ptr<const Compiled> compiled_vertex,compiled_pixel;
 const auto probe_graphics_stage=[&](U shader,Gen5ShaderStage stage,const auto&,uint32_t,uint32_t){
   auto c=std::make_shared<Compiled>();c->ok=stage==Gen5ShaderStage::Vertex?vertex_ok:pixel_ok;
   c->spirv={uint32_t(shader),uint32_t(stage)};
   c->info.buffers.push_back(Gen5BufferBinding{.guest_address=0x300000,.byte_count=4,.read=true});
   c->info.images.push_back(Gen5ImageBinding{.guest_address=0x400000,.width=16,.height=16,.read=true});
   return c;
 };
NATIVE
FALLBACK
 assert(diagnostic.render_target_address==0x900000&&diagnostic.render_target_width==128);
 // The scanner can change ONLY heuristic guesses; all real native arguments
 // and fresh resource callbacks above are equal for old/new routes.
 if(selected&&native_queue&&!capture&&!original&&full)assert(diagnostic.texture_address==0xdead0000);
 return {native_arguments,scanner_reads,binding_reads,native_calls,native_reads,cpu_fallbacks,
   diagnostic.texture_guesses_omitted,vulkan_graphics};
}
int main(){
 memory[0x100000].resize(0x400);memory[0x200000].resize(4);
 memory[0x300000].resize(4);memory[0x400000].resize(4);
 const uint32_t descriptor[]{0x2000,0x38u<<20u|3u<<30u,31u|(127u<<14u),0};
 std::memcpy(memory[0x100000].data(),descriptor,sizeof(descriptor));
 for(bool capture:{false,true})for(bool metadata:{false,true})for(bool indexed:{false,true})
 for(bool success:{false,true})for(bool admission:{false,true})for(unsigned count:{0u,6u}){
   full=true;execute_ok=success;readable=admission;
   auto a=run(true,false,capture,true,metadata,count,indexed);
   auto b=run(false,true,capture,true,metadata,count,indexed);
   assert(a.args==b.args&&a.bindings==b.bindings&&a.calls==b.calls&&a.reads==b.reads&&a.success==b.success);
   // The normal managed setting must reach the SAME production omission path
   // without any marker. Capture/failure/fresh shader resources stay identical.
   auto managed=run(false,false,capture,true,metadata,count,indexed,true);
   assert(b.args==managed.args&&b.bindings==managed.bindings&&b.scans==managed.scans);
   assert(b.calls==managed.calls&&b.reads==managed.reads&&b.success==managed.success&&b.omitted==managed.omitted);
   assert(!a.fallbacks&&!b.fallbacks); // Even native refusal NEVER invents CPU repair.
   if(capture)assert(a.scans==b.scans&&!b.omitted);
   else assert(!a.scans.empty()&&b.scans.empty()&&b.omitted);
   auto off=run(false,false,capture,true,metadata,count,indexed);
   assert(off.scans==a.scans&&off.args==a.args&&off.bindings==a.bindings&&!off.omitted);
 }
 // Rejected/missing compiled stages and every native failure keep the same
 // functional route and no-CPU-fallback policy, with no late heuristic scan.
 full=true;readable=true;execute_ok=true;
 for(bool v:{false,true})for(bool p:{false,true}){
   vertex_ok=v;pixel_ok=p;auto a=run(true,false,false,true,false,6,true),b=run(false,true,false,true,false,6,true);
   assert(a.args==b.args&&a.bindings==b.bindings&&a.calls==b.calls&&!b.fallbacks&&b.scans.empty());
 }
 vertex_ok=pixel_ok=true;full=false;
 auto a=run(true,false,false,false,false,6,true),b=run(false,true,false,false,false,6,true);
 assert(a.scans==b.scans&&a.args==b.args&&a.fallbacks==1&&b.fallbacks==1&&!b.omitted);
 assert(g_ps5_diagnostic_texture_scan_stats.omitted_draws>0&&g_ps5_diagnostic_texture_scan_stats.eager_draws>0);
}
'''
        fixture = fixture.replace('DRAW', draw).replace('RESOLVER', resolver).replace(
            'OLD_ROUTE', old_route).replace('ROUTE', route).replace('NATIVE', native).replace(
                'FALLBACK', fallback).replace('DCB_POLICY', dcb_policy)
        self.execute(fixture)


if __name__ == '__main__':
    unittest.main()
