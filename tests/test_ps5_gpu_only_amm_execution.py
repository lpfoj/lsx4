"""Execute real PS5 GPU-only transfer and mapping identity paths, without CPU access."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class GpuOnlyAmm(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_gpu_only_file_transfers_permissions_partial_io_and_aba(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        types = '\n'.join(execution.block(source, signature) + ';' for signature in (
            'struct RegisteredMapping {', 'class GuestMappingRegistry {', 'struct AmmGuestMapping {'))
        functions = execution.block(source, 'bool TransferGpuOnlyAmmLocked(')
        functions += '\n' + execution.block(source, 'bool Ps5GpuCopyLeaseSelected(')
        functions += '\n' + execution.block(source, 'class GpuGuestMemoryContext {') + ';'


        functions=functions.replace('std::unique_lock<std::mutex>&', 'std::unique_lock<Mutex>&')
        metadata=(ROOT/'src/executor/ps5_desktop/agc_color_metadata.h').as_posix()
        self.execute('#include "'+metadata+'"\n'+r'''
#include <array>
#include <atomic>
#include <algorithm>
#include <cassert>
#include <cerrno>
#include <cstdint>
#include <cstring>
#include <limits>
#include <map>
#include <mutex>
#include <string>
#include <vector>
#include <thread>
#include <utility>
using ssize_t=int64_t;
#define off_t int64_t
#define F_OK 0
int access(const char*,int){return -1;}
bool Ps5DirectClearDiagnosticPreserved(){return false;}
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2,LSX4_PS5_GUEST_EXECUTE=4;
constexpr uint64_t Ps5DirectMemorySize=4096;
''' + types + r'''
thread_local bool locked=false;
struct Mutex{std::mutex m;void lock(){assert(!locked);m.lock();locked=true;}
 void unlock(){assert(locked);locked=false;m.unlock();}};
struct {Mutex mutex;GuestMappingRegistry mappings;std::vector<AmmGuestMapping> amm_guest_mappings;
 int amm_physical_fd=7;std::atomic<bool> shutdown_requested=false;size_t active_gpu_memory_contexts=0;}g_runtime;
struct Snapshot{bool ReadCaptured(uint64_t,void*,size_t){assert(false);return false;}};
thread_local Snapshot* g_active_submit_resource_snapshot=nullptr;
std::array<uint8_t,4096> physical{};
bool interrupt_once=false,zero_io=false;unsigned calls=0,observed=0;
ssize_t pread(int fd,void* output,size_t n,off_t offset){
 assert(locked&&fd==7&&offset>=0&&n<=physical.size()-offset);++calls;
 if(interrupt_once){interrupt_once=false;errno=EINTR;return -1;}
 if(zero_io)return 0;n=std::min(n,size_t(3));std::memcpy(output,physical.data()+offset,n);return n;}
ssize_t pwrite(int fd,const void* input,size_t n,off_t offset){
 assert(locked&&fd==7&&offset>=0&&n<=physical.size()-offset);++calls;
 if(interrupt_once){interrupt_once=false;errno=EINTR;return -1;}
 if(zero_io)return 0;n=std::min(n,size_t(3));std::memcpy(physical.data()+offset,input,n);return n;}
void ObserveActiveSubmitWrite(uint64_t,const void*,size_t){assert(!locked);++observed;}
void ObserveActiveSubmitWrite(uint64_t,size_t){assert(!locked);++observed;}
''' + functions + r'''
int main(){
 constexpr uint64_t a=0x50000000,b=0x60000000;
 g_runtime.mappings.Insert({a,64,0,"gpu-only",true});
 g_runtime.amm_guest_mappings.push_back({a,64,256,0,false,0x30});
 assert(!g_runtime.mappings.Find(a,1,1)&&!g_runtime.mappings.Find(a,1,2));
 assert(g_runtime.active_gpu_memory_contexts==0);
 {GpuGuestMemoryContext temporary;assert(g_runtime.active_gpu_memory_contexts==1);}
 assert(g_runtime.active_gpu_memory_contexts==0);
 GpuGuestMemoryContext admitted;uint64_t input=0x7766554433221100,output=0;
 interrupt_once=true;
 assert(GpuGuestMemoryContext::Write(&admitted,a+8,&input,8)&&observed==1&&calls==4);
 interrupt_once=true;
 assert(GpuGuestMemoryContext::Read(&admitted,a+8,&output,8)&&output==input&&calls==8);
 uint32_t srt=0xdeadbeef;
 assert(GpuGuestMemoryContext::ReadDword(&admitted,a+8,&srt)&&srt==0x33221100);
 auto scalar_calls=calls;
 assert(!GpuGuestMemoryContext::ReadDword(&admitted,a+62,&srt)&&srt==0x33221100&&calls==scalar_calls);
 assert(!GpuGuestMemoryContext::ReadDword(nullptr,a+8,&srt)&&srt==0x33221100);
 assert(!GpuGuestMemoryContext::ReadDword(&admitted,a+8,nullptr)&&calls==scalar_calls);
 zero_io=true;
 assert(!GpuGuestMemoryContext::ReadDword(&admitted,a+8,&srt)&&srt==0x33221100);
 zero_io=false;
 uint64_t physical_value=0;std::memcpy(&physical_value,physical.data()+264,8);assert(physical_value==input);
 // A second GPU alias addresses the same physical file, not a stale CPU copy.
 g_runtime.mappings.Insert({b,64,0,"alias",true});
 g_runtime.amm_guest_mappings.push_back({b,64,256,0,false,0x30});
 assert(!GpuGuestMemoryContext::Read(&admitted,b+8,&output,8));
 GpuGuestMemoryContext fresh;
 assert(GpuGuestMemoryContext::Read(&fresh,b+8,&output,8)&&output==input);
 input=99;assert(GpuGuestMemoryContext::Write(&fresh,b+8,&input,8));
 assert(GpuGuestMemoryContext::Read(&admitted,a+8,&output,8)&&output==99);
 auto before=calls;
 assert(!GpuGuestMemoryContext::Read(&fresh,a+60,&output,8)&&calls==before);
 assert(!GpuGuestMemoryContext::Read(&fresh,UINT64_MAX-4,&output,8));
 g_runtime.amm_guest_mappings[0].gpu_protection=0x10;
 assert(!GpuGuestMemoryContext::Write(&fresh,a,&input,8)&&calls==before);
 g_runtime.amm_guest_mappings[0].gpu_protection=0x20;
 assert(!GpuGuestMemoryContext::Read(&fresh,a,&output,8)&&calls==before);
 assert(!GpuGuestMemoryContext::ReadDword(&fresh,a,&srt)&&srt==0x33221100&&calls==before);
 assert(GpuGuestMemoryContext::Write(&fresh,a,&input,8));
 g_runtime.amm_guest_mappings[0].gpu_protection=0x30;
 zero_io=true;assert(!GpuGuestMemoryContext::Read(&fresh,a,&output,8));zero_io=false;
 // ABA of the same GPU-only address is denied by the original context.
 g_runtime.mappings.EraseExact(a,64,true);g_runtime.mappings.Insert({a,64,0,"replacement",true});
 before=calls;assert(!GpuGuestMemoryContext::Write(&fresh,a,&input,8)&&calls==before);
 assert(!GpuGuestMemoryContext::ReadDword(&fresh,a,&srt)&&srt==0x33221100&&calls==before);
 GpuGuestMemoryContext replacement;
 g_runtime.amm_physical_fd=-1;assert(!GpuGuestMemoryContext::Read(&replacement,a,&output,8));
 g_runtime.amm_physical_fd=7;g_runtime.amm_guest_mappings[0].direct_offset=UINT64_MAX;
 assert(!GpuGuestMemoryContext::Read(&replacement,a+8,&output,8)&&calls==before);
 g_runtime.amm_guest_mappings[0].direct_offset=Ps5DirectMemorySize-4;
 assert(!GpuGuestMemoryContext::Read(&replacement,a,&output,8)&&calls==before);
 g_runtime.shutdown_requested=true;
 assert(!GpuGuestMemoryContext::Read(&replacement,b,&output,8));
 assert(!GpuGuestMemoryContext::Read(nullptr,b,&output,8));
 assert(!GpuGuestMemoryContext::ReadDword(&replacement,b,&srt)&&srt==0x33221100);
 assert(GpuGuestMemoryContext::Read(&replacement,0,nullptr,0));
}
''')

    def test_compile_callbacks_use_admitted_gpu_read_path(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')

        self.assertEqual(source.count('ShaderCompileDependencies::Capture captured_reads{'), 2)
        for block in source.split('ShaderCompileDependencies::Capture captured_reads{')[1:]:
            self.assertIn('&GpuGuestMemoryContext::ReadDword, &compile_memory', block[:160])
        self.assertIn('compile_request.read_memory = &Lsx4::Ps5Desktop::ShaderCompileDependencies::Capture::Read;', source)
        self.assertIn('request.read_memory = &Lsx4::Ps5Desktop::ShaderCompileDependencies::Capture::Read;', source)
        self.assertIn('compile_request.read_memory_context = &captured_reads;', source)
        self.assertIn('request.read_memory_context = &captured_reads;', source)
        recorder = (ROOT/'src/executor/ps5_desktop/shader_compile_dependencies.h').read_text()
        self.assertIn('capture.reader(capture.context, address, &value)', recorder)
        self.assertNotIn('reinterpret_cast', recorder)
        reader = execution.block(source, 'static bool ReadDword(')
        self.assertLess(reader.index('if (!Read('), reader.index('*output = next'))
        self.assertNotIn('TryReadGuestValue', reader)


if __name__ == '__main__':
    unittest.main()
