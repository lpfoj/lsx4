"""Execute the actual legacy APR read, not a replacement file-I/O algorithm."""
import hashlib
import json
from pathlib import Path
import unittest
from tests import test_ps5_amm_immutable_page_watch_execution as base
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]


def reverse_apr_runtime(source):
    for prefix in (
        b'#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)\n    // The established Android entry',
        b'#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)\n        if (local_apr_read) {',
        b'#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)\n        if (local_apr_read && bytes_read) {',
    ):
        assert source.count(prefix) == 1
        start = source.index(prefix)
        end = source.index(b'#endif\n', start) + len(b'#endif\n')
        source = source[:start] + source[end:]
    changes = [
        ('#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)\n'
         '            !(local_apr_read\n'
         '                ? (HasLocalGuestAccessLocked(destination, requested_size, LSX4_PS5_GUEST_WRITE) &&\n'
         '                   Ps5OutputBeforeHostExposureLocked(destination, requested_size))\n'
         '                : HasAccessLocked(destination, requested_size, LSX4_PS5_GUEST_WRITE))) {\n'
         '#else\n            !HasAccessLocked(\n'
         '                destination, requested_size,\n                LSX4_PS5_GUEST_WRITE)) {\n#endif',
         '            !HasAccessLocked(\n                destination, requested_size,\n                LSX4_PS5_GUEST_WRITE)) {'),
        ('#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)\n'
         '                local_apr_read ? local_apr_bytes.data() : reinterpret_cast<void*>(destination), 1,\n'
         '#else\n                reinterpret_cast<void*>(destination), 1,\n#endif',
         '                reinterpret_cast<void*>(destination), 1,'),
    ]
    for new, old in changes:
        new, old = new.encode(), old.encode()
        assert source.count(new) == 1
        source = source.replace(new, old)
    return source


class LegacyAprLocalRead(unittest.TestCase):
    execute = base.ImmutablePhysicalPages.execute

    def prefix(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text()


        start = source.index('bool TryReadAprFile(')
        end = source.index('bool TryConstructAprCommandBuffer(', start)
        fn = source[start:end].replace('::fseeko(', 'Seek(')
        api = (ROOT / 'src/executor/ps5_desktop/runtime_api.h').as_posix()
        return base.PREAMBLE + '#include "' + api + '"\n' + r'''
#define __ANDROID__ 1
#include <filesystem>
#include <unordered_map>
#include <mutex>
#include <cstdio>
#include <limits>
#include <sys/types.h>
#define ANDROID_LOG_INFO 4
#define ANDROID_LOG_WARN 5
int __android_log_print(int,const char*,const char*,...){return 0;}
namespace Lsx4::Translation {struct HleBridgeRequest {
 std::array<uint64_t,6>integer_arguments{};uint64_t guest_stack{};};}
bool selected=true,rebind=false;unsigned exposed{},observed{},appended{};
bool output_ok=true;unsigned output_observations{};
namespace Lsx4::Ps5Desktop {
bool Ps5TitleScopedDiagnosticEnabled(const char*){return selected;}
bool Gen5CommandAdmitsOwner(uint64_t){return true;}}
struct Mapping {uint64_t owner_token{1};};
struct Registry {Mapping m;
 const Mapping*Find(uint64_t a,uint64_t n,unsigned rights){
  return rights==2&&a>=base&&a-base<=data.size()&&n<=data.size()-(a-base)?&m:nullptr;}};
struct Runtime {std::mutex mutex;std::atomic<bool>scoped_imports{};
 std::unordered_map<uint32_t,std::filesystem::path>apr_files;uint64_t apr_read_count{};Registry mappings;}g_runtime;
Watch*watch;
bool HasLocalGuestAccessLocked(uint64_t a,uint64_t n,unsigned rights){return g_runtime.mappings.Find(a,n,rights);}
bool Ps5OutputBeforeHostExposureLocked(uint64_t a,uint64_t n){assert(a==base&&n<=data.size());++output_observations;return output_ok;}
bool HasAccessLocked(uint64_t a,uint64_t n,unsigned rights){
 if(!HasLocalGuestAccessLocked(a,n,rights))return false;++exposed;return watch->ExposeVirtual(a,n);}
uint64_t offset{};
bool TryReadGuestBytes(uint64_t a,void*p,size_t n){if(a!=0x1008||n!=8)return false;memcpy(p,&offset,n);return true;}
uint64_t OrbisError(uint32_t x){return x;}
bool TryAppendAprCompactRead(const Lsx4::Translation::HleBridgeRequest&,unsigned,uint64_t&){assert(false);return false;}
constexpr size_t AprReadFileRecordSize=0x30;
std::array<uint8_t,0x30>record;
bool TryAppendAprRecord(uint64_t,const void*p,size_t n){assert(n==record.size());memcpy(record.data(),p,n);++appended;return true;}
void ObserveActiveSubmitWrite(uint64_t,const void*,size_t){++observed;}
void ReportPs5TestAssetOpenFailure(const std::string&){}
bool Ps5DiagnosticFaultProbeEnabled(){return false;}
int Seek(FILE*f,off_t n,int whence){if(selected)assert(output_observations>0);
 if(rebind)++g_runtime.mappings.m.owner_token;return fseek(f,long(n),whence);}
void file(size_t n){FILE*f=fopen("apr-input.bin","wb");assert(f);assert(fwrite(source.data(),1,n,f)==n);assert(!fclose(f));
 g_runtime.apr_files[7]="apr-input.bin";}
auto request(size_t n){Lsx4::Translation::HleBridgeRequest r;r.guest_stack=0x1000;
 r.integer_arguments={1,0,0,7,base,n};return r;}
''' + fn

    def test_selected_and_original_return_same_bytes_but_only_local_route_keeps_new_pages_watchable(self):
        self.execute(self.prefix() + r'''
int main(){for(int mode=0;mode<2;++mode){Watch w;Model m;start(w,m);views(w);watch=&w;
 selected=mode;exposed=observed=0;data.fill(0);for(size_t i=0;i<source.size();++i)source[i]=uint8_t(i*17+i/19);
 file(16384);auto r=request(16384);uint64_t result=99;assert(TryReadAprFile(r,result)&&!result);
 assert(!memcmp(data.data(),source.data(),16384));uint64_t count{};memcpy(&count,record.data()+0x20,8);assert(count==16384);
 Gen5MemoryContentProof proof;
 if(mode){assert(!exposed&&observed==1);assert(w.Compare(base,expected(16384),proof)==true);
  assert(w.Compare(base,expected(16384),proof)==true&&w.stats.certified==1);}
 else{assert(exposed==1&&!observed);assert(!w.Compare(base,expected(16384),proof).has_value());}
 assert(w.Disable());}}
''')

    def test_short_read_preserves_tail_offset_and_completion_count(self):
        self.execute(self.prefix() + r'''
int main(){Watch w;Model m;start(w,m);views(w);watch=&w;source.fill(42);file(13);data.fill(77);offset=5;
 uint64_t result=99;assert(TryReadAprFile(request(100),result)&&!result);
 for(unsigned i=0;i<8;++i)assert(data[i]==42);for(unsigned i=8;i<100;++i)assert(data[i]==77);
 uint64_t count{},where{};memcpy(&count,record.data()+0x20,8);memcpy(&where,record.data()+0x18,8);
 assert(count==8&&where==5&&observed==1&&!exposed);assert(w.Disable());}
''')

    def test_mapping_aba_during_io_refuses_to_write_replacement_owner(self):
        self.execute(self.prefix() + r'''
int main(){Watch w;Model m;start(w,m);views(w);watch=&w;source.fill(42);file(4096);data.fill(77);rebind=true;
 uint64_t result=99;assert(TryReadAprFile(request(4096),result)&&result==OrbisError(0x80020101));
 for(auto b:data)assert(b==77);assert(!appended&&!observed&&!exposed);assert(w.Disable());}
''')

    def test_gpu_output_publication_is_preserved_and_failure_refuses_before_copy(self):
        self.execute(self.prefix() + r'''
int main(){Watch w;Model m;start(w,m);views(w);watch=&w;source.fill(42);file(4096);data.fill(77);
 uint64_t result{};output_ok=false;
 assert(TryReadAprFile(request(4096),result)&&result==OrbisError(0x80020101));
 assert(output_observations==1&&!exposed&&!observed&&!appended);
 for(auto b:data)assert(b==77);
 output_ok=true;assert(TryReadAprFile(request(4096),result)&&!result);
 assert(output_observations==2&&observed==1&&appended==1&&!exposed);
 assert(!memcmp(data.data(),source.data(),4096));assert(w.Disable());}
''')

    def test_invalid_permission_missing_file_and_zero_length_do_not_publish_data(self):
        self.execute(self.prefix() + r'''
int main(){Watch w;Model m;start(w,m);views(w);watch=&w;data.fill(77);uint64_t result{};
 auto r=request(4096);assert(TryReadAprFile(r,result)&&result==OrbisError(0x80020002));
 source.fill(42);file(4096);r.integer_arguments[4]=base+data.size();
 assert(TryReadAprFile(r,result)&&result==OrbisError(0x80020101));assert(!observed&&!appended);
 r=request(0);assert(TryReadAprFile(r,result)&&!result&&appended==1&&!observed&&!exposed);
 for(auto b:data)assert(b==77);assert(w.Disable());}
''')

    def test_ps4_runtime_tokens_equal_exact_r69_and_default_fallback_unchanged(self):
        from tests.test_ps5_gpu_content_ps4_isolation_execution import GpuContentPs4Isolation
        rel='src/executor/ps5_desktop/runtime_api.cpp'
        current=(ROOT/rel).read_bytes();old=reverse_apr_runtime(current)
        inputs=json.loads(Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-sons-r69-20261028/source-inputs-after.json').read_text())
        self.assertEqual(hashlib.sha256(old).hexdigest(),inputs[rel])
        pp=GpuContentPs4Isolation();self.assertEqual(pp.preprocess(old.decode()),pp.preprocess(current.decode()))


if __name__=='__main__':unittest.main()
