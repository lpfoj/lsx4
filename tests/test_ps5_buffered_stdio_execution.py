"""Execute real fread, including partial elements, lease lifetime and cache authority."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_local_guest_access_execution as local_access

ROOT = Path(__file__).resolve().parents[1]


class BufferedStdio(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def fixture(self, instrument_read=False):
        src = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        fn = support.block(src, 'bool TryGuestStdioRead(')
        if instrument_read:
            fn = fn.replace('std::fread(', 'ReadProbe(')
        return local_access.LocalGuestAccess().fixture() + r'''
#include <condition_variable>
#include <thread>
#include <chrono>
#include <cstdlib>
namespace Lsx4::Translation {struct HleBridgeRequest{std::array<uint64_t,6>integer_arguments{};};}
using Request=Lsx4::Translation::HleBridgeRequest;
std::atomic<bool>fail_buffer{};
void*operator new(size_t n){if(fail_buffer.exchange(false))throw std::bad_alloc();
 if(auto*p=std::malloc(n?n:1))return p;throw std::bad_alloc();}
void operator delete(void*p)noexcept{std::free(p);}
void operator delete(void*p,size_t)noexcept{std::free(p);}
FILE*stream_with(const void*data,size_t bytes){auto*f=std::tmpfile();assert(f);
 assert(std::fwrite(data,1,bytes,f)==bytes);std::rewind(f);return f;}
unsigned host_reads{},raw_guest_reads{};
std::mutex io_mutex;std::condition_variable io_changed;bool block_io{},entered{},release_io{};
size_t ReadProbe(void*destination,size_t size,size_t count,FILE*stream){
 const auto address=reinterpret_cast<uint64_t>(destination);
 if(address>=base&&address<base+memory.size())++raw_guest_reads;else++host_reads;
 {std::unique_lock lock{io_mutex};if(block_io){entered=true;io_changed.notify_all();
  io_changed.wait(lock,[]{return release_io;});}}
 return std::fread(destination,size,count,stream);
}
''' + fn

    def test_partial_elements_all_bytes_eof_pushback_and_whole_span_errors(self):
        self.execute(self.fixture(instrument_read=True) + r'''
int main(){start();const char text[]="abcdefg";auto*file=stream_with(text,7);
 g_runtime.stdio_files.push_back({42,file});const auto address=base+49152;
 Request request;uint64_t result=99;std::fill(memory.begin(),memory.end(),0xa5);
 request.integer_arguments={address,3,3,42};assert(TryGuestStdioRead(request,result)&&result==2);
 assert(std::memcmp(reinterpret_cast<void*>(address),text,7)==0&&memory[49152+7]==0xa5);
 assert(std::ftell(file)==7&&std::feof(file)&&!std::ferror(file));
 assert(host_reads==1&&!raw_guest_reads&&!g_ps5_gpu_outputs.observations&&pin(address,4096));
 assert(std::ungetc('Q',file)=='Q');request.integer_arguments={address,2,2,42};
 assert(TryGuestStdioRead(request,result)&&result==0&&memory[49152]=='Q'&&std::feof(file));
 std::rewind(file);auto count=host_reads;
 request.integer_arguments={base+memory.size()-1,2,2,42};
 assert(TryGuestStdioRead(request,result)&&result==0&&std::ftell(file)==0&&host_reads==count);
 request.integer_arguments={address,UINT64_MAX,2,42};assert(TryGuestStdioRead(request,result)&&!result&&host_reads==count);
 request.integer_arguments={address,0,7,42};assert(TryGuestStdioRead(request,result)&&!result&&host_reads==count);
 request.integer_arguments={address,1,7,99};assert(TryGuestStdioRead(request,result)&&!result&&host_reads==count);
 request.integer_arguments={0,1,7,42};assert(TryGuestStdioRead(request,result)&&!result&&host_reads==count);
 assert(g_ps5_immutable_pages.Disable());std::fclose(file);
}
''')

    def test_loaded_bytes_certify_and_allocation_refusal_retains_kernel_exposure(self):
        self.execute(self.fixture(instrument_read=True) + r'''
int main(){start();std::array<uint8_t,4096>content;content.fill(0x39);
 auto*file=stream_with(content.data(),content.size());g_runtime.stdio_files.push_back({42,file});
 const auto address=base+49152;Request request;request.integer_arguments={address,1,4096,42};uint64_t result;
 assert(TryGuestStdioRead(request,result)&&result==4096&&host_reads==1&&!raw_guest_reads);
 assert(pin(address,4096)&&!g_ps5_gpu_outputs.observations);
 Gen5MemoryContentProof proof;assert(g_ps5_immutable_pages.Compare(address,content,proof)==true);
 auto compares=g_ps5_immutable_pages.stats.comparisons.load();
 for(unsigned i=0;i<200;++i)assert(g_ps5_immutable_pages.Compare(address,content,proof)==true);
 assert(g_ps5_immutable_pages.stats.comparisons==compares&&g_ps5_immutable_pages.stats.certified==200);
 // Refused host buffering keeps the old checked path. A real kernel guest
 // pointer is exposed/unprotected BEFORE fread, including an already armed page.
 std::rewind(file);fail_buffer=true;
 assert(TryGuestStdioRead(request,result)&&result==4096);fail_buffer=false;
 assert(host_reads==1&&raw_guest_reads==1&&g_ps5_gpu_outputs.observations==1);
 assert(!pin(address,4096)&&!g_ps5_immutable_pages.Compare(address,content,proof).has_value());
 assert(g_ps5_immutable_pages.Disable());std::fclose(file);
}
''')

    def test_stream_close_and_mapping_removal_wait_until_copy_is_finished(self):
        self.execute(self.fixture(instrument_read=True) + r'''
int main(){start();const char text[]="payload";auto*file=stream_with(text,7);
 g_runtime.stdio_files.push_back({42,file});const auto address=base+49152;
 Request request;request.integer_arguments={address,1,7,42};uint64_t result=0;
 block_io=true;std::atomic<bool>started{},closed{};
 std::thread reader([&]{assert(TryGuestStdioRead(request,result)&&result==7);});
 {std::unique_lock lock{io_mutex};io_changed.wait(lock,[]{return entered;});}
 std::thread closer([&]{started=true;std::lock_guard lock{g_runtime.mutex};
  // An actual close/remap only sees the completed local destination copy.
  assert(std::memcmp(reinterpret_cast<void*>(address),text,7)==0);
  assert(g_runtime.stdio_files.size()==1);g_runtime.stdio_files.clear();
  assert(g_runtime.mappings.EraseExact(base,memory.size(),true)==1);
  std::fclose(file);closed=true;});
 while(!started)std::this_thread::yield();std::this_thread::sleep_for(std::chrono::milliseconds(10));assert(!closed);
 {std::lock_guard lock{io_mutex};release_io=true;io_changed.notify_all();}
 reader.join();closer.join();assert(closed&&!g_ps5_gpu_outputs.observations);
 assert(g_ps5_immutable_pages.Disable());
}
''')


if __name__ == '__main__':
    unittest.main()
