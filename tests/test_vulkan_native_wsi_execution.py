"""Execute the new native-ICD loader and WSI refusal boundaries, not regex-only mocks."""
from pathlib import Path
import re
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]

class NativeAndroidWsiTests(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_real_namespace_factory_validates_inputs_and_preserves_vendor_ancestry(self):
        source=(ROOT/'externals/libadrenotools/src/driver.cpp').read_text()
        factory=execution.block(source,'void *adrenotools_open_custom_icd(')
        factory=factory.replace('struct stat','struct FixtureStat').replace('lstat(', 'FixtureLstat(')
        self.execute(r'''
#include <cassert>
#include <cstring>
#include <string>
struct Namespace {int tag;};
static Namespace parent{1}, child{2};
static bool ready=true, regular=true, present=true, links=true, creation=true;
static unsigned parentKind=1;
static unsigned opens=0;
constexpr int ANDROID_NAMESPACE_TYPE_SHARED=2;
struct FixtureStat {int st_mode;};
#define S_ISREG(value) ((value)==1)
static int FixtureLstat(const char* name, struct FixtureStat* st) {
 assert(std::string(name)=="/private/slots/libvulkan.so");st->st_mode=regular?1:0;return present?0:-1;
}
static bool linkernsbypass_load_status(){return ready;}
static Namespace* android_get_exported_namespace(const char* name){
 if(std::string(name)=="sphal")return parentKind==1?&parent:nullptr;
 assert(std::string(name)=="vendor");return parentKind==2?&parent:nullptr;
}
static Namespace* android_create_namespace(const char* name,const char* search,
 const char* defaults,int type,const char* permitted,Namespace* owner){
 assert(std::string(name)=="adrenotools-custom-icd" && std::string(search)=="/private/slots/");
 assert(!defaults && !permitted && owner==(parentKind?&parent:nullptr) && type==ANDROID_NAMESPACE_TYPE_SHARED);
 return creation?&child:nullptr;
}
static bool linkernsbypass_link_namespace_to_default_all_libs(Namespace* ns){assert(ns==&child);return links;}
static void* linkernsbypass_namespace_dlopen(const char* name,int mode,Namespace* ns){
 assert(std::string(name)=="libvulkan.so" && mode==3 && ns==&child);++opens;return reinterpret_cast<void*>(4);
}
''' + factory + r'''
int main(){
 assert(!adrenotools_open_custom_icd(3,nullptr,"libvulkan.so"));
 for(const char* dir:{"","relative/","/private/slots"})assert(!adrenotools_open_custom_icd(3,dir,"libvulkan.so"));
 for(const char* name:{"","../libvulkan.so","/libvulkan.so","foo\\bar.so"})
  assert(!adrenotools_open_custom_icd(3,"/private/slots/",name));
 assert(opens==0);
 ready=false;assert(!adrenotools_open_custom_icd(3,"/private/slots/","libvulkan.so"));ready=true;
 present=false;assert(!adrenotools_open_custom_icd(3,"/private/slots/","libvulkan.so"));present=true;
 regular=false;assert(!adrenotools_open_custom_icd(3,"/private/slots/","libvulkan.so"));regular=true;
 creation=false;assert(!adrenotools_open_custom_icd(3,"/private/slots/","libvulkan.so"));creation=true;
 links=false;assert(!adrenotools_open_custom_icd(3,"/private/slots/","libvulkan.so"));links=true;
 assert(opens==0);
 assert(adrenotools_open_custom_icd(3,"/private/slots/","libvulkan.so")==reinterpret_cast<void*>(4));
 assert(opens==1);
 parentKind=2;assert(adrenotools_open_custom_icd(3,"/private/slots/","libvulkan.so"));
 parentKind=0;assert(adrenotools_open_custom_icd(3,"/private/slots/","libvulkan.so"));
 assert(opens==3);
}
''')

    def test_actual_preflight_refuses_every_missing_native_wsi_command(self):
        source=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_driver_axis.cpp').read_text()
        preflight=execution.block(source,'const char* PreflightLocked(')
        surface=execution.block(preflight,'if (native_android_wsi) {')
        disposable=execution.block(preflight,'if (disposable_probe) {')
        swapchain=execution.block(disposable,'if (native_android_wsi) {')
        family=execution.block(preflight,'if (native_android_wsi && family != "panvk") {')
        self.assertIn('CustomDriverFamily(',preflight)
        self.assertLess(preflight.index(family),preflight.index('if (disposable_probe)'))
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstring>
#include <string>
static const char* missing="";
static unsigned queries=0, instances=0, devices=0;
static void* instance=reinterpret_cast<void*>(1);
static void* logical_device=reinterpret_cast<void*>(2);
static void* gipa(void* owner,const char* name){assert(owner==instance);++queries;return std::strcmp(name,missing)?instance:nullptr;}
static void* get_device_proc_addr(void* owner,const char* name){assert(owner==logical_device);++queries;return std::strcmp(name,missing)?logical_device:nullptr;}
static void destroy_instance(void* owner,void*){assert(owner==instance);++instances;}
static void destroy_device(void* owner,void*){assert(owner==logical_device);++devices;}
static const char* Surface(bool native_android_wsi){
''' + surface + r'''
 return nullptr;
}
static const char* Swapchain(bool native_android_wsi){
''' + swapchain + r'''
 return nullptr;
}
static const char* Family(bool native_android_wsi,const std::string& family){
''' + family + r'''
 return nullptr;
}
int main(){
 for(auto name:{"vkCreateAndroidSurfaceKHR","vkDestroySurfaceKHR","vkGetPhysicalDeviceSurfaceSupportKHR",
   "vkGetPhysicalDeviceSurfaceCapabilitiesKHR","vkGetPhysicalDeviceSurfaceFormatsKHR","vkGetPhysicalDeviceSurfacePresentModesKHR"}){
  missing=name;instances=devices=0;assert(Surface(true));assert(instances==1 && devices==0);
  queries=0;assert(!Surface(false));assert(queries==0);
 }
 for(auto name:{"vkCreateSwapchainKHR","vkDestroySwapchainKHR","vkGetSwapchainImagesKHR","vkAcquireNextImageKHR","vkQueuePresentKHR"}){
  missing=name;instances=devices=0;assert(Swapchain(true));assert(instances==1 && devices==1);
  queries=0;assert(!Swapchain(false));assert(queries==0);
 }
 missing="";assert(!Surface(true) && !Swapchain(true));
 for(auto value:{"turnip","radv","","system"}){
  instances=0;assert(Family(true,value));assert(instances==1);assert(!Family(false,value));
 }
 assert(!Family(true,"panvk"));
}
''')

    def test_route_selection_retains_safety_and_restores_failed_probe_evidence(self):
        source=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_driver_axis.cpp').read_text()
        select=execution.block(source,'PFN_vkGetInstanceProcAddr SelectGetInstanceProcAddr(')
        system=execution.block(select,'if (!state.requested_turnip) {')
        self.assertNotIn('open_icd(',system)
        branch=execution.block(select,'if (native_wsi_hint && state.turnip_library_dir != state.native_library_dir) {')
        for guard in ('adrenotools_open_custom_icd','vk_icdGetInstanceProcAddr',
                      'PreflightLocked(native_gipa, disposable_probe, true)',
                      'const State before_probe = state;', 'state = before_probe;',
                      'state.native_wsi_unavailable_reason = reason;',
                      'state.loader_route = "native-android-icd";'):
            self.assertIn(guard,branch)
        self.assertLess(select.index(branch),select.index('open_libvulkan(RTLD_NOW'))
        self.assertIn('state.loader_route = "android-loader";',select)
        self.assertIn('{"loaderRoute", state.loader_route}',source)
        self.assertIn('{"nativeWsiUnavailableReason", state.native_wsi_unavailable_reason}',source)
        self.assertIn('state.loader_route = "system";',execution.block(source,'PFN_vkGetInstanceProcAddr FallbackLocked('))

    def test_production_selector_executes_complete_native_legacy_and_system_routes(self):
        source=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_driver_axis.cpp').read_text()
        state=execution.block(source,'struct State {')+';'
        select=execution.block(source,'PFN_vkGetInstanceProcAddr SelectGetInstanceProcAddr(')
        fallback=execution.block(source,'PFN_vkGetInstanceProcAddr FallbackLocked(')
        json_header=(ROOT/'externals/json/single_include/nlohmann/json.hpp').as_posix()
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <string>
#include <string_view>
''' + '#include "'+json_header+'"\n' + r'''
using PFN_vkGetInstanceProcAddr=void*(*)(void*,const char*);
using OpenCustomIcdFn=void*(*)(int,const char*,const char*);
using OpenLibvulkanFn=void*(*)(int,int,const char*,const char*,const char*,const char*,const char*,void**);
constexpr int RTLD_NOW=2, RTLD_LOCAL=0, AdrenoToolsDriverCustom=1;
constexpr std::string_view AdrenoToolsName="helper.so", MainHookName="main.so", HookImplName="hook.so", TurnipName="driver.so";
''' + state + r'''
static State state;
static std::mutex state_mutex;
static unsigned native_opens=0,legacy_opens=0,native_probes=0,legacy_probes=0,options=0,restores=0;
static bool helper_ready=true,native_export=true,native_gipa_ready=true,legacy_ready=true,legacy_gipa_ready=true;
static const char* native_failure=nullptr;
static const char* legacy_failure=nullptr;
static void* SystemGipa(void*,const char*){return nullptr;}
static void* NativeGipa(void*,const char*){return nullptr;}
static void* LegacyGipa(void*,const char*){return nullptr;}
static auto LibraryPath(std::string_view name){return std::filesystem::path(state.native_library_dir)/name;}
static auto TurnipLibraryPath(){return std::filesystem::path(state.turnip_library_dir)/TurnipName;}
static bool IsRegularFile(const std::filesystem::path&){return true;}
static int android_get_device_api_level(){return 34;}
static bool DriverNameContains(std::string_view name,std::string_view needle){return name.find(needle)!=std::string_view::npos;}
static void ApplyTurnipAutotuneMarkerLocked(){++options;}
static void ApplyTurnipDebugOptionsLocked(){++options;}
static void RestoreTurnipAutotuneEnvironmentLocked(){++restores;}
static void RefreshStatusLocked(){}
static void* dlopen(const std::filesystem::path::value_type*,int){return helper_ready?reinterpret_cast<void*>(1):nullptr;}
static void* OpenIcd(int,const char* directory,const char* name){
 assert(std::string(directory).ends_with('/') && std::string(name)==TurnipName);
 ++native_opens;return reinterpret_cast<void*>(2);
}
static void* OpenLoader(int,int,const char*,const char*,const char*,const char*,const char*,void**){
 ++legacy_opens;return legacy_ready?reinterpret_cast<void*>(3):nullptr;
}
static void* dlsym(void* owner,const char* name){
 if(owner==reinterpret_cast<void*>(1)){
  if(std::string(name)=="adrenotools_open_custom_icd")return native_export?reinterpret_cast<void*>(&OpenIcd):nullptr;
  assert(std::string(name)=="adrenotools_open_libvulkan");return reinterpret_cast<void*>(&OpenLoader);
 }
 if(owner==reinterpret_cast<void*>(2)){
  assert(std::string(name)=="vk_icdGetInstanceProcAddr");return native_gipa_ready?reinterpret_cast<void*>(&NativeGipa):nullptr;
 }
 assert(owner==reinterpret_cast<void*>(3) && std::string(name)=="vkGetInstanceProcAddr");
 return legacy_gipa_ready?reinterpret_cast<void*>(&LegacyGipa):nullptr;
}
static const char* PreflightLocked(PFN_vkGetInstanceProcAddr gipa,bool disposable,bool native=false){
 assert(disposable);
 if(native){
  assert(gipa==NativeGipa);++native_probes;
  state.driver_id="native-partial";state.mapping_verified=true;state.logical_device_probe_passed=true;
  if(native_failure)return native_failure;
  state.effective="panvk";return nullptr;
 }
 assert(gipa==LegacyGipa);++legacy_probes;
 // Failed native evidence must not leak into the complete old-loader preflight.
 assert(state.driver_id.empty() && !state.mapping_verified && !state.logical_device_probe_passed);
 if(legacy_failure)return legacy_failure;
 state.effective="panvk";return nullptr;
}
''' + fallback + '\n' + select + r'''
static void Reset(std::string_view label="PanVK",std::string_view entry="libvulkan_panfrost.so"){
 state=State{};state.requested_turnip=true;
 state.native_library_dir=(std::filesystem::current_path()/"native").generic_string();
 state.turnip_library_dir=(std::filesystem::current_path()/"slot").generic_string();
 std::filesystem::create_directory("slot");
 std::ofstream(std::filesystem::path(state.turnip_library_dir)/"package.json")
  <<nlohmann::json{{"label",label},{"originalEntry",entry}};
 native_opens=legacy_opens=native_probes=legacy_probes=options=restores=0;
 helper_ready=native_export=native_gipa_ready=legacy_ready=legacy_gipa_ready=true;
 native_failure=legacy_failure=nullptr;
}
int main(){
 Reset();assert(SelectGetInstanceProcAddr(SystemGipa,true)==NativeGipa);
 assert(state.loader_route=="native-android-icd" && state.effective=="panvk");
 assert(native_opens==1 && native_probes==1 && !legacy_opens && !options);
 assert(state.native_wsi_icd==reinterpret_cast<void*>(2));
 // Repeated selection cannot replace the loader owning already-created handles.
 assert(SelectGetInstanceProcAddr(LegacyGipa,true)==NativeGipa && native_opens==1);

 Reset();native_failure="native-refused";
 assert(SelectGetInstanceProcAddr(SystemGipa,true)==LegacyGipa);
 assert(native_probes==1 && legacy_probes==1 && state.loader_route=="android-loader");
 assert(state.native_wsi_unavailable_reason=="native-refused" && state.fallback_reason=="none");
 assert(state.native_wsi_icd==reinterpret_cast<void*>(2));

 for(bool missing_export:{false,true}){
  Reset();native_export=!missing_export;native_gipa_ready=missing_export;
  assert(SelectGetInstanceProcAddr(SystemGipa,true)==LegacyGipa);
  assert(!native_probes && legacy_probes==1 && state.native_wsi_unavailable_reason=="native-icd-loader-unavailable");
 }
 for(auto pair:{std::pair{"Turnip","libvulkan_turnip.so"},std::pair{"RADV","libvulkan_radeon.so"}}){
  Reset(pair.first,pair.second);assert(SelectGetInstanceProcAddr(SystemGipa,true)==LegacyGipa);
  assert(!native_opens && !native_probes && legacy_probes==1);
  assert(options==(std::string(pair.first)=="Turnip"?2u:0u));
 }
 Reset();state.turnip_library_dir=state.native_library_dir;
 assert(SelectGetInstanceProcAddr(SystemGipa,true)==LegacyGipa && !native_opens && options==2);
 Reset();state.requested_turnip=false;
 assert(SelectGetInstanceProcAddr(SystemGipa,true)==SystemGipa && !native_opens && !legacy_opens);

 for(unsigned failure=0;failure<3;++failure){
  Reset();native_failure="native-refused";
  if(failure==0)legacy_ready=false;
  if(failure==1)legacy_gipa_ready=false;
  if(failure==2)legacy_failure="legacy-refused";
  assert(SelectGetInstanceProcAddr(SystemGipa,true)==SystemGipa);
  assert(state.loader_route=="system" && state.effective=="system" && restores==1);
  assert(!state.mapping_verified && !state.logical_device_probe_passed);
  assert(state.native_wsi_unavailable_reason=="native-refused");
 }
 Reset();helper_ready=false;
 assert(SelectGetInstanceProcAddr(SystemGipa,true)==SystemGipa && restores==1 && !native_opens);
}
''')

if __name__=='__main__':unittest.main()
