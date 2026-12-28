"""Execute real PS5 classifier/dispatcher source against the unguarded old path.

The immutable index is not a result/binding cache. Exhaustive byte substitutions,
collision chains, duplicate FIRST semantics and real dispatch control are tested;
decoder/FreeType doubles below are NOT a media or glyph correctness claim.
"""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from tests.test_exact_snapshot_retry_execution import block
from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'src/executor/ps5_desktop'
HEADER = (BASE / 'exact_nid_index.h').as_posix()
JSON = (BASE / 'json2_provider.cpp').read_text(encoding='utf-8')
FONT = (BASE / 'font_runtime.inl').read_text(encoding='utf-8')
AV = (BASE / 'avplayer_provider.cpp').read_text(encoding='utf-8')


def versions(source):
    return ('#undef LSX4_PS5_DESKTOP_PATH\nnamespace Old {\n' + source + '\n}\n'
            '#define LSX4_PS5_DESKTOP_PATH 1\nnamespace New {\n' + source + '\n}\n')


def declaration(text, start):
    return text[text.index(start):text.index(';', text.index(start)) + 1]


JSON_CLASSIFIER = declaration(JSON, 'enum Op {') + '\n' + block(JSON, 'Op Lookup(')
FONT_TABLE = declaration(FONT, 'constexpr std::string_view Ps5FontNids[] =')
AV_TABLE = declaration(AV, 'constexpr std::array<std::string_view, 27> Symbols')
CLASSIFIERS = ('namespace Json {\n' + JSON_CLASSIFIER + '\n}\nnamespace Font {\n' +
               FONT_TABLE + '\n' + block(FONT, 'bool IsPs5FontNid(') +
               '\n}\nnamespace Av {\n' + AV_TABLE + '\n' +
               block(AV, 'bool IsSymbol(') + '\n}\n')

PREAMBLE = r'''
#include <algorithm>
#include <array>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <limits>
#include <map>
#include <memory>
#include <mutex>
#include <ranges>
#include <span>
#include <string>
#include <string_view>
#include <tuple>
#include <unordered_map>
#include <vector>
// The production old font spelling is C++23; other test code needs only C++20.
#if !defined(__cpp_lib_ranges_contains)
namespace std::ranges {
template<class R,class V> bool contains(const R& r,const V& v) {
 return std::ranges::find(r,v)!=std::ranges::end(r);
}
}
#endif
''' + '#include "' + HEADER + '"\nusing namespace Lsx4::Ps5Desktop;\n'


class ExactNidExecution(unittest.TestCase):
    def execute(self, source, includes=()):
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-exact-nid-') as directory:
            cpp, exe = Path(directory)/'test.cpp', Path(directory)/'test.exe'
            cpp.write_text(source, encoding='utf-8')
            args = ([f'/I{p}' for p in includes] + [str(cpp), f'/Fe:{exe}'] if msvc
                    else ['-I'+str(p) for p in includes] + [str(cpp), '-o', str(exe)])
            compiled = subprocess.run(compiler+args, cwd=directory, env=env,
                                      capture_output=True, text=True)
            self.assertEqual(compiled.returncode, 0, compiled.stdout+compiled.stderr)
            ran = subprocess.run([str(exe)], cwd=directory, capture_output=True, text=True)
            self.assertEqual(ran.returncode, 0, ran.stdout+ran.stderr)
            return ran.stdout

    def test_actual_all_keys_every_byte_prefixes_aliases_and_no_caller_cache(self):
        self.assertEqual(len(re.findall(r'\{"[^"\n]+",', JSON_CLASSIFIER)), 61)
        self.assertEqual(len(re.findall(r'"[A-Za-z0-9+\-]{11}"', FONT_TABLE)), 30)
        self.assertEqual(len(re.findall(r'"[A-Za-z0-9+\-]{11}"', AV_TABLE)), 27)
        self.execute(PREAMBLE + versions(CLASSIFIERS) + r'''
void Check(std::string_view s) {
 assert(int(Old::Json::Lookup(s))==int(New::Json::Lookup(s)));
 assert(Old::Font::IsPs5FontNid(s)==New::Font::IsPs5FontNid(s));
 assert(Old::Av::IsSymbol(s)==New::Av::IsSymbol(s));
}
int main() {
 std::vector<std::string_view> known;
''' + '\n'.join('known.push_back("'+s+'");' for s in
                re.findall(r'\{"([^"\n]+)",', JSON_CLASSIFIER)) + r'''
 for(auto s:Old::Font::Ps5FontNids)known.push_back(s);
 for(auto s:Old::Av::Symbols)known.push_back(s);
 known.push_back("eBTreZ84JFY");
 assert(known.size()==119);
 for(auto original:known) {
  Check(original);
  for(size_t n=0;n<=original.size();++n)Check(original.substr(0,n));
  Check(std::string(original)+"#A#A");Check("prefix"+std::string(original));
  for(size_t pos=0;pos<11;++pos)for(unsigned byte=0;byte<256;++byte) {
   std::string changed(original);changed[pos]=static_cast<char>(byte);Check(changed);
  }
  // Reused and unaligned views must classify the CURRENT bytes, not old ownership.
  for(size_t offset=0;offset<16;++offset) {
   std::array<char,48> buffer{};std::memcpy(buffer.data()+offset,original.data(),11);
   auto view=std::string_view(buffer.data()+offset,11);Check(view);
   buffer[offset]^=0x80;Check(view);buffer[offset]^=0x80;Check(view);
  }
 }
 Check(std::string_view{});
 for(size_t n=0;n<40;++n)Check(std::string(n,'x'));
}
''')

    def test_collision_chains_first_value_non11_extensions_and_guard_page(self):

        mask64 = (1 << 64) - 1
        def bucket(s):
            lo, hi = int.from_bytes(s[:8], 'little'), int.from_bytes(s[8:], 'little')
            h = lo ^ ((hi * 0x9e3779b97f4a7c15) & mask64)
            h = ((h ^ (h >> 30)) * 0xbf58476d1ce4e5b9) & mask64
            h = ((h ^ (h >> 27)) * 0x94d049bb133111eb) & mask64
            return (h ^ (h >> 31)) & 31
        collisions = []
        for i in range(10000):
            s = f'{i:011d}'.encode()
            if bucket(s) == 0:
                collisions.append(s.decode())
                if len(collisions) == 9:
                    break
        self.assertEqual(len(collisions), 9)

        fixture = ','.join('{"'+s+'",'+str(i)+'}' for i,s in enumerate(collisions[:8]))
        fixture += ',{"'+collisions[2]+'",99},{"future-alias",100}'
        extended = CLASSIFIERS.replace(
            'symbols[] = {', 'symbols[] = {{"future-alias",ValueCtor},')
        extended = extended.replace(
            '{"zQtLRTqceMY",UnsupportedMutation}};',
            '{"zQtLRTqceMY",UnsupportedMutation},{"qBMjqyBn3OM",Type}};')
        extended = extended.replace('Ps5FontNids[] = {',
                                    'Ps5FontNids[] = {"future-alias",')
        extended = extended.replace('std::array<std::string_view, 27> Symbols{',
                                    'std::array<std::string_view, 28> Symbols{"future-alias",')
        self.execute(PREAMBLE + r'''
#ifdef _WIN32
#include <windows.h>
#else
#include <sys/mman.h>
#include <unistd.h>
#endif
''' + versions(extended) + '\nconstexpr std::pair<std::string_view,int> entries[]{'+fixture+r'''};
constexpr auto collisionIndex=MakeExactNidIndex(entries);
static_assert(collisionIndex.BucketCount==32);
static_assert(collisionIndex.Find(entries[2].first)==2);
constexpr std::array<std::string_view,0> empty{};
constexpr auto emptyIndex=MakeExactNidIndex(empty);
static_assert(emptyIndex.Find("unknownNid0")==emptyIndex.NotFound);
int main() {
 for(size_t i=0;i<8;++i)assert(collisionIndex.Find(entries[i].first)==i);
''' + 'assert(collisionIndex.Find("'+collisions[8]+'") == collisionIndex.NotFound);\n' + r'''
 assert(collisionIndex.Find("future-alias")==collisionIndex.NotFound);
 assert(Old::Json::Lookup("future-alias")==New::Json::Lookup("future-alias"));
 assert(New::Json::Lookup("future-alias")==New::Json::ValueCtor);
 assert(Old::Json::Lookup("qBMjqyBn3OM")==Old::Json::ValueCtor);
 assert(New::Json::Lookup("qBMjqyBn3OM")==New::Json::ValueCtor);
 assert(New::Font::IsPs5FontNid("future-alias"));
 assert(New::Av::IsSymbol("future-alias"));
 // A readable eleven-byte view ends immediately at a no-access page. This
 // catches accidental word loads extending past the exact input span.
#ifdef _WIN32
 SYSTEM_INFO info{};GetSystemInfo(&info);size_t page=info.dwPageSize;
 auto* p=static_cast<char*>(VirtualAlloc(nullptr,page*2,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE));
 assert(p);DWORD old{};assert(VirtualProtect(p+page,page,PAGE_NOACCESS,&old));
#else
 size_t page=sysconf(_SC_PAGESIZE);
 auto* p=static_cast<char*>(mmap(nullptr,page*2,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0));
 assert(p!=MAP_FAILED);assert(mprotect(p+page,page,PROT_NONE)==0);
#endif
 std::memcpy(p+page-11,entries[0].first.data(),11);
 assert(collisionIndex.Find(std::string_view(p+page-11,11))==0);
 assert(collisionIndex.Find(std::string_view(p+page,0))==collisionIndex.NotFound);
 assert(collisionIndex.Find(std::string_view(p+page,12))==collisionIndex.NotFound);
#ifdef _WIN32
 assert(VirtualFree(p,0,MEM_RELEASE));
#else
 assert(munmap(p,page*2)==0);
#endif
}
''')

    def test_actual_json_handler_tree_callbacks_errors_old_vs_ps5(self):


        outputs=[]
        for enabled in (False, True):
            source = ('#define LSX4_PS5_DESKTOP_PATH 1\n' if enabled else
                      '#undef LSX4_PS5_DESKTOP_PATH\n')
            source += '#include "'+(BASE/'json2_provider.cpp').as_posix()+'"\n'
            source += '#include "'+(ROOT/'tests/ps5_json2_probe.cpp').as_posix()+'"\n'
            outputs.append(self.execute(source, [ROOT/'src', ROOT/'externals/json/include']))
        self.assertEqual(outputs[0],outputs[1])

    def test_actual_font_and_av_dispatch_control_old_vs_ps5(self):



        font_backend = r'''
namespace Lsx4::Translation { struct HleBridgeRequest {
 std::array<uint64_t,6> integer_arguments{};
 std::array<uint64_t,8> floating_arguments{};uint64_t guest_stack{};
}; }
struct GlyphMetrics {long width{},height{},horiBearingX{},horiBearingY{},horiAdvance{},vertBearingX{},vertBearingY{},vertAdvance{};};
struct Bitmap {unsigned width{},rows{};int pitch{};unsigned char* buffer{};unsigned char pixel_mode{};};
struct Glyph {GlyphMetrics metrics;Bitmap bitmap;int bitmap_left{},bitmap_top{};};
struct FaceSize {struct {long ascender{},height{};} metrics;};
struct Face {FaceSize* size{};Glyph* glyph{};};
using FT_Face=Face*;using FT_Library=void*;using FT_Long=long;
using FT_ULong=unsigned long;using FT_F26Dot6=long;
constexpr int FT_LOAD_DEFAULT=0,FT_RENDER_MODE_NORMAL=0,FT_PIXEL_MODE_GRAY=2;
int FT_Done_Face(FT_Face){return 0;} int FT_Done_FreeType(FT_Library){return 0;}
int FT_Init_FreeType(FT_Library*){return 1;}
int FT_New_Memory_Face(FT_Library,const unsigned char*,FT_Long,long,FT_Face*){return 1;}
int FT_Set_Char_Size(FT_Face,FT_F26Dot6,FT_F26Dot6,unsigned,unsigned){return 1;}
int FT_Load_Char(FT_Face,FT_ULong,int){return 1;}int FT_Render_Glyph(Glyph*,int){return 1;}
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2;
struct {std::mutex mutex;} g_runtime;
std::array<unsigned,4> font_io{};
bool HasAccessLocked(uint64_t,uint64_t,unsigned){return false;}
bool TryReadGuestBytes(uint64_t,void*,size_t){++font_io[0];return false;}
bool TryWriteGuestBytes(uint64_t,const void*,size_t){++font_io[1];return false;}
bool TryWriteGuestU64(uint64_t p,uint64_t v){return TryWriteGuestBytes(p,&v,8);}
template<class T>bool TryReadGuestValue(uint64_t p,T&v){return TryReadGuestBytes(p,&v,sizeof(v));}
bool TryAllocateLibcHeap(uint64_t,uint64_t,uint64_t&,uint64_t){++font_io[2];return false;}
void FreeLibcHeap(uint64_t,uint64_t){++font_io[3];}
uint64_t OrbisError(uint32_t v){return static_cast<uint64_t>(static_cast<int64_t>(static_cast<int32_t>(v)));}
'''
        av_backend = r'''
using namespace Lsx4::Ps5Desktop::AvPlayer;
using Clock=std::chrono::steady_clock;
constexpr int32_t Invalid=-2140536831,Failed=-2140536830,Unsupported=-2140536828;
std::atomic<bool> provenance_enabled{true};unsigned backend_calls{};
bool ProbeSample(uint64_t){return true;}
void Trace(const char*,int64_t=0,int64_t=0){++backend_calls;}
bool Valid(const InitData&){++backend_calls;return false;}
bool ReadPath(const GuestAccess&,uint64_t,std::string& path,uint32_t=0){++backend_calls;path="fixture";return true;}
struct Format {unsigned nb_streams{1};};Format format_fixture;
struct Player {
 InitData init{};Format* format{};std::mutex mutex;
 bool busy{},closed{},playing{true},paused{},loop{},software2{},seek_video_frame_pending{true};
 Clock::time_point pause_clock{};Clock::duration paused_time{};
 unsigned frames{},stream_probes{};uint64_t video_requests{};
 std::atomic<uint64_t> active_snapshot{1},time_snapshot{},video_contentions{};
 std::vector<std::pair<int,int>> events;
 Player(const GuestAccess&,const InitData&i):init(i){}
 void Close(){++backend_calls;closed=true;}
 void ClearDecode(){++backend_calls;playing=false;}
 void Info(uint64_t,StreamInfoEx&i){++backend_calls;i.type=1;i.duration=7;i.details.video.base.width=640;}
 int Open(const std::string&,unsigned){++backend_calls;return 0;}
 int Start(uint64_t=0){++backend_calls;return 0;}
 int Enable(uint64_t,bool){++backend_calls;return 0;}
 uint64_t Time(){++backend_calls;return 42;}
 bool Frame(bool,FrameInfoEx&){++backend_calls;return true;}
 void EndIfDrained(){++backend_calls;}
 int Jump(uint64_t){++backend_calls;return 0;}
 void Events(){++backend_calls;}
};
struct Registry {std::mutex mutex;uint64_t next{1};std::unordered_map<uint64_t,std::shared_ptr<Player>> players;};
Registry& Players(){static Registry r;return r;}
auto Seed(const GuestAccess& a,unsigned scenario) {
 Players().players.clear();backend_calls=0;
 auto p=std::make_shared<Player>(a,InitData{});
 p->busy=scenario==3;p->closed=scenario==4;
 if(scenario==2||scenario==6)p->format=&format_fixture;
 Players().players.emplace(0x55,p);return p;
}
auto State(const std::shared_ptr<Player>&p){return std::tuple{
 Players().players.size(),p->busy,p->closed,p->playing,p->paused,p->loop,
 p->software2,p->seek_video_frame_pending,p->events,backend_calls};}
'''
        dispatches = ('namespace Font {\n' + FONT + '\n}\nnamespace Av {\n' +
                      av_backend + AV_TABLE + '\n' + block(AV, 'bool IsSymbol(') +
                      '\n' + block(AV, 'bool Dispatch(') + '\n}\n')
        source = PREAMBLE + '#include "'+(BASE/'avplayer_abi.h').as_posix()+'"\n'
        source += font_backend + versions(dispatches) + r'''
int main() {
 std::vector<std::string_view> known;
'''
        source += '\n'.join('known.push_back("'+s+'");' for s in
                            re.findall(r'\{"([^"\n]+)",', JSON_CLASSIFIER))
        source += r'''
 for(auto s:Old::Font::Ps5FontNids)known.push_back(s);
 for(auto s:Old::Av::Symbols)known.push_back(s);
 known.push_back("eBTreZ84JFY");known.push_back("unknownNid0");
 known.push_back("");known.push_back("eBTreZ84JFY#A#A");
 for(auto nid:known) {
  for(unsigned scenario=0;scenario<2;++scenario) {
   Lsx4::Translation::HleBridgeRequest request;
   request.integer_arguments.fill(scenario?0x55:0);
   request.guest_stack=scenario?0x1000:0;
   uint64_t old_result=0xcafef00d,new_result=old_result;
   font_io={};bool old_found=Old::Font::TryGuestFontOperation(nid,request,old_result);auto old_io=font_io;
   font_io={};bool new_found=New::Font::TryGuestFontOperation(nid,request,new_result);
   assert(old_found==new_found&&old_result==new_result&&old_io==font_io);
   assert(Old::Font::g_ps5_fonts.objects.empty()&&New::Font::g_ps5_fonts.objects.empty());
  }
  for(unsigned scenario=0;scenario<7;++scenario) {
   std::array<unsigned,3> io{};
   Lsx4::Ps5Desktop::AvPlayer::GuestAccess access;
   if(scenario) {
    access.read=[&](uint64_t,void*p,size_t n){++io[0];if(scenario==1)return false;std::memset(p,0,n);return true;};
    access.write=[&](uint64_t,const void*,size_t){++io[1];return scenario!=1;};
    access.writable=[&](uint64_t,size_t){++io[2];return scenario!=1;};
    access.call=[](uint64_t,std::span<const uint64_t>,uint64_t&){return false;};
   }
   std::array<uint64_t,6> args{0x55,scenario==6?UINT64_MAX:1,0,0,0,0};
   const auto span=std::span<const uint64_t>(args).first(scenario==5?0:6);
   auto old_player=Old::Av::Seed(access,scenario);
   auto new_player=New::Av::Seed(access,scenario);
   uint64_t old_result=0xcafef00d,new_result=old_result;
   io={};bool old_found=Old::Av::Dispatch(nid,span,old_result,access);auto old_io=io;
   io={};bool new_found=New::Av::Dispatch(nid,span,new_result,access);
   assert(old_found==new_found&&old_result==new_result&&old_io==io);
   assert(Old::Av::State(old_player)==New::Av::State(new_player));
  }
 }
}
'''
        self.execute(source)


if __name__ == '__main__':
    unittest.main()
