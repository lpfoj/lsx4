"""Execute actual flip submission and swapchain construction against owned WSI stubs."""
from pathlib import Path
import os,subprocess,tempfile,unittest

ROOT=Path(os.environ.get('LSX4_WSI_TEST_ROOT',Path(__file__).resolve().parents[1]))

def extract(text,signature):
    start=text.index(signature);brace=text.index(' {\n',start)+1;end=brace+1;depth=1
    while depth:
        depth+=(text[end]=='{')-(text[end]=='}');end+=1
    return text[start:end]

PREAMBLE=r'''
#include <cassert>
#include <memory>
#include <mutex>
#include <functional>
#include <utility>
#include <stdexcept>
#include <array>
#include <string_view>
#include <atomic>
using s32=int;using s64=long long;using u32=unsigned;using u64=unsigned long long;
#define __ANDROID__ 1
#define LOG_ERROR(...) ((void)0)
#define ASSERT_MSG(v,...) assert(v)
#define ANDROID_LOG_WARN 1
template<class...T>void __android_log_print(T...){ }
template<class...T>void ExecutorLogVideoOutPortState(T...){ }
namespace Common::ParityTrace{
struct Json{struct Value{template<class T>Value&operator=(T&&){return *this;}}v;static Json object(){return{};}Value&operator[](const char*){return v;}};
bool IsEnabled(){return false;}enum class Domain{VideoOut};enum class Contract{MustEqual};enum class Stage{None};
struct Location{s64 submit,draw;Stage stage;s32 slot;u64 ordinal;};
template<class T>u64 Hex(T v){return static_cast<u64>(v);}void Emit(Domain,const char*,Contract,Location,Json){}
}
namespace Libraries::Kernel{u64 sceKernelReadTsc(){return 123;}}
struct Attribute{unsigned pixel_format=0,width=1280,height=720,pitch_in_pixel=1280,tiling_mode=1;};
struct Slot{int group_index=0;u64 address_left=0x100000;};
struct Group{Attribute attrib;};
namespace Libraries::VideoOut{
struct VideoOutPort{
 std::mutex port_mutex;
 struct Status{int flip_pending_num=0,gc_queue_num=0;u64 submit_tsc=0,count=0;}flip_status;
 std::array<Slot,16>buffer_slots{};std::array<Group,1>groups{};
 s32 ResolveRegisteredBufferIndex(s32 index){return index>=-1&&index<16?index:-1;}
};
struct VideoOutDriver{bool SubmitFlip(VideoOutPort*,s32,s64,bool=false);void SubmitFlipInternal(VideoOutPort*,s32,s64,bool);};
}
struct FakePresenter{};std::unique_ptr<FakePresenter> presenter;
struct FakeLiverpool{unsigned flushes=0,commands=0;void FlushForPresentationForExecutor(){++flushes;}void SendCommand(std::function<void()>fn){++commands;fn();}};
std::unique_ptr<FakeLiverpool> liverpool;
bool cpu_connected=false,vulkan_available=true;unsigned init_attempts=0,cpu_frames=0,vulkan_frames=0;
Libraries::VideoOut::VideoOutPort* active_port=nullptr;
PIGLET_SELECTION_SOURCE
namespace Libraries::GnmDriver{
bool ExecutorEnsureGnmPresenter(const char*){
 if(presenter)return true;
 ++init_attempts;
 // Initializing while holding the VideoOut port mutex would deadlock replay.
 assert(active_port->port_mutex.try_lock());active_port->port_mutex.unlock();
 if(cpu_connected||!vulkan_available)return false;
 presenter=std::make_unique<FakePresenter>();return true;
}}
void Libraries::VideoOut::VideoOutDriver::SubmitFlipInternal(VideoOutPort*,s32 index,s64,bool){
 if(index==-1)return;
 if(presenter)++vulkan_frames;else{cpu_connected=true;++cpu_frames;}
}
'''

FLIP_MAIN=r'''
int main(){
 using namespace Libraries::VideoOut;
 auto reset=[](){presenter.reset();liverpool=std::make_unique<FakeLiverpool>();cpu_connected=false;vulkan_available=true;init_attempts=cpu_frames=vulkan_frames=0;Libraries::Piglet::g_surface_renderer_selected=false;};
 VideoOutDriver driver;
 {reset();VideoOutPort port;active_port=&port;assert(driver.SubmitFlip(&port,0,7));
#ifdef LSX4_PS5_DESKTOP_PATH
 assert(init_attempts==0&&cpu_frames==1);
#else
 assert(Libraries::GnmDriver::ExecutorEnsureGnmPresenter("later-gnm"));
 assert(init_attempts==1&&vulkan_frames==1&&cpu_frames==0&&!cpu_connected);
#endif
 assert(port.flip_status.flip_pending_num==1&&port.flip_status.gc_queue_num==0&&liverpool->commands==1);}
 {reset();VideoOutPort port;active_port=&port;presenter=std::make_unique<FakePresenter>();assert(driver.SubmitFlip(&port,0,7));assert(init_attempts==0&&vulkan_frames==1&&liverpool->flushes==1);}
 {reset();VideoOutPort port;active_port=&port;vulkan_available=false;assert(driver.SubmitFlip(&port,0,7));assert(cpu_frames==1&&cpu_connected&&!presenter&&port.flip_status.flip_pending_num==1);}
 {reset();VideoOutPort port;active_port=&port;assert(!driver.SubmitFlip(&port,99,7));assert(init_attempts==0&&cpu_frames==0&&port.flip_status.flip_pending_num==0);}
 {reset();VideoOutPort port;active_port=&port;port.flip_status.flip_pending_num=17;assert(!driver.SubmitFlip(&port,0,7));assert(init_attempts==0&&cpu_frames==0&&port.flip_status.flip_pending_num==17);}
 {reset();VideoOutPort port;active_port=&port;assert(driver.SubmitFlip(&port,-1,7));assert(init_attempts==0&&cpu_frames==0&&!cpu_connected);}
 {reset();VideoOutPort port;active_port=&port;presenter=std::make_unique<FakePresenter>();assert(driver.SubmitFlip(&port,0,7,true));assert(init_attempts==0&&vulkan_frames==1&&port.flip_status.gc_queue_num==1&&liverpool->commands==0);}
 {reset();VideoOutPort port;active_port=&port;liverpool.reset();assert(driver.SubmitFlip(&port,0,7));assert(init_attempts==0&&cpu_frames==1);}
 {reset();VideoOutPort port;active_port=&port;Libraries::Piglet::SelectSurfaceRenderer();assert(Libraries::Piglet::IsSurfaceRendererSelected());assert(driver.SubmitFlip(&port,0,7));assert(init_attempts==0&&cpu_frames==1&&!presenter);}
}
'''

SWAP_PREAMBLE=r'''
#include <cassert>
#include <stdexcept>
#include <memory>
using u32=unsigned;
#define __ANDROID__ 1
namespace vk{struct Extent2D{u32 width=1280,height=720;};}
namespace Frontend{struct WindowSDL{unsigned GetWidth()const{return 1280;}unsigned GetHeight()const{return 720;}};}
struct Instance{bool host_ui=true;bool UseHostUiComposition()const{return host_ui;}const Instance&GetInstance()const{return *this;}void destroySurfaceKHR(void*)const;};
static unsigned initialized=0,destroyed=0,surface_destroyed=0;static u32 next_count=3;static bool next_surface=true,next_swapchain=true,next_extent=true;
void Instance::destroySurfaceKHR(void*)const{++surface_destroyed;}
namespace ImGui::Core{void Initialize(const Instance&,const Frontend::WindowSDL&,u32 count,int){++initialized;assert(count>=2);}}
struct Swapchain{
 const Instance&instance;const Frontend::WindowSDL&window;void*surface=nullptr;void*swapchain=nullptr;std::shared_ptr<void>native_window_owner;
 u32 image_count=0;vk::Extent2D extent;struct{int format=0;}surface_format;
 Swapchain(const Instance&,const Frontend::WindowSDL&);
 void Create(u32,u32){image_count=next_count;surface=next_surface?this:nullptr;swapchain=next_swapchain?this:nullptr;if(!next_extent)extent={0,0};}
 void Destroy(){++destroyed;swapchain=nullptr;image_count=0;}
};
'''
SWAP_MAIN=r'''
int main(){
 Frontend::WindowSDL window;
 auto attempt=[&](bool host_ui){Instance instance{host_ui};try{Swapchain chain(instance,window);return true;}catch(const std::runtime_error&){return false;}};
 next_count=0;next_surface=next_swapchain=false;assert(!attempt(true));assert(initialized==0&&destroyed==1&&surface_destroyed==1);
 next_count=3;next_surface=next_swapchain=true;assert(attempt(true));assert(initialized==1);
 next_count=1;assert(attempt(false));assert(initialized==1);
 assert(!attempt(true));assert(initialized==1);
 next_count=3;next_extent=false;assert(!attempt(true));assert(initialized==1);
 next_extent=true;next_swapchain=false;assert(!attempt(false));assert(initialized==1);
}
'''

class WsiOwnershipExecution(unittest.TestCase):
    def compile_run(self,name,source,ps5=False):
        from tools.run_host_tests_with_sdk import compiler_command
        command,environment,msvc=compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-wsi-') as temp:
            path=Path(temp);unit=path/(name+'.cpp');unit.write_text(source);exe=path/(name+'.exe')
            if msvc:args=command+['/utf-8',*(['/DLSX4_PS5_DESKTOP_PATH=1'] if ps5 else []),str(unit),'/Fe:'+str(exe)]
            else:args=command+[*(['-DLSX4_PS5_DESKTOP_PATH=1'] if ps5 else []),str(unit),'-o',str(exe)]
            result=subprocess.run(args,env=environment,cwd=path,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            result=subprocess.run([str(exe)],cwd=path,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
    def flip_source(self):
        text=(ROOT/'funnel-arm/src/core/libraries/videoout/driver.cpp').read_text(encoding='utf-8')
        piglet=(ROOT/'funnel-arm/src/core/libraries/piglet/piglet_android.cpp').read_text(encoding='utf-8')
        selection='namespace Libraries::Piglet{std::atomic_bool g_surface_renderer_selected{false};'+extract(piglet,'void SelectSurfaceRenderer(')+extract(piglet,'bool IsSurfaceRendererSelected(')+'}'
        return PREAMBLE.replace('PIGLET_SELECTION_SOURCE',selection)+'namespace Libraries::VideoOut{'+extract(text,'bool VideoOutDriver::SubmitFlip(')+'}\n'+FLIP_MAIN
    def test_ps4_first_frame_ownership_and_existing_fallback(self):
        self.compile_run('ps4-flip',self.flip_source())
    def test_ps5_submission_preserved(self):
        self.compile_run('ps5-flip',self.flip_source(),ps5=True)
    def test_unready_swapchain_cannot_publish_an_empty_frame_pool(self):
        text=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_swapchain.cpp').read_text(encoding='utf-8')
        self.compile_run('swapchain-ready',SWAP_PREAMBLE+extract(text,'Swapchain::Swapchain(')+SWAP_MAIN)

if __name__=='__main__':unittest.main()
