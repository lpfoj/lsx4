"""Execute actual PS5 AudioOut2 lifecycle, exact guest ABI and queue publication."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class AudioOut2Execution(execution.ExactSnapshotRetry):
    def check_android_diagnostic(self, enabled):
        source=(ROOT/'src/executor/ps5_desktop/audio_out2_runtime.inl').read_text(encoding='utf-8')
        begin=source.index('    auto finish =')
        end=source.index('    auto context_for =',begin)
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <mutex>
#include <string>
#include <string_view>
#include <unordered_map>
#define __ANDROID__ 1
constexpr int F_OK=0,SYS_gettid=1;
int checks{},opens{},closes{},records{};
''' + f'constexpr bool enabled={str(enabled).lower()};\n' + r'''
int access(const char* p,int){++checks;assert(std::string(p).ends_with("diag-ps5-waits"));return enabled?0:-1;}
int getpid(){return 123;}long syscall(int){return 124;}
FILE* probe_open(const char* p,const char* mode){++opens;
 assert(std::string(p).ends_with("ps5-audio2-probe.log")&&std::string(mode)=="a");
 return reinterpret_cast<FILE*>(1);}
int probe_close(FILE*){++closes;return 0;}
int probe_print(FILE*,const char*,...){++records;return 0;}
namespace std {using ::probe_open;using ::probe_close;using ::probe_print;}
#define fopen probe_open
#define fclose probe_close
#define fprintf probe_print
uint64_t OrbisError(uint32_t error){return uint64_t(int64_t(int32_t(error)));}
int main(){
 const std::array<uint64_t,6> a{1,2,3,4,5,6};
 const std::string_view symbol="pDmme7Bgm6E";uint64_t result=0xface;
''' + source[begin:end] + r'''
 for(unsigned i=0;i<100000;++i){assert(finish(0x80268001));
  assert(result==OrbisError(0x80268001));assert(a[0]==1&&a[5]==6);}
 assert(checks==1&&opens==closes&&records==opens);
 if(enabled)assert(records==18);else assert(records==0);
}
''')

    def test_android_diagnostic_default_off(self):
        self.check_android_diagnostic(False)

    def test_android_diagnostic_bounded_and_read_only(self):
        self.check_android_diagnostic(True)

    def test_audio2_actual_lifecycle_and_pacing(self):
        header = (ROOT/'src/executor/ps5_desktop/audio_out2_runtime.inl').as_posix()
        self.execute(r'''
#include <algorithm>
#include <array>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <memory>
#include <mutex>
#include <string_view>
#include <thread>
#include <unordered_map>
#include <unordered_set>
#include <vector>
struct Runtime {std::mutex mutex; std::atomic<bool> shutdown_requested{};} g_runtime;
constexpr int LSX4_PS5_GUEST_WRITE=2;
alignas(16) std::array<unsigned char, 262144> memory{};
bool HasAccessLocked(uint64_t a,size_t n,int) {
 auto base=reinterpret_cast<uint64_t>(memory.data());
 return a>=base && a-base<=memory.size() && n<=memory.size()-(a-base);
}
bool TryReadGuestBytes(uint64_t a,void* d,size_t n){
 if(!HasAccessLocked(a,n,0))return false; std::memcpy(d,(void*)a,n);return true;}
bool TryWriteGuestBytes(uint64_t a,const void* s,size_t n){
 if(!HasAccessLocked(a,n,0))return false;std::memcpy((void*)a,s,n);return true;}
bool TryWriteGuestU64(uint64_t a,uint64_t v){return TryWriteGuestBytes(a,&v,8);}
uint64_t OrbisError(uint32_t v){return static_cast<uint64_t>(static_cast<int64_t>(static_cast<int32_t>(v)));}
namespace Lsx4::Translation {struct HleBridgeRequest{std::array<uint64_t,8> integer_arguments{};};}
namespace Lsx4::Ps5Desktop {
 struct Ps5AudioPortConfig {uint32_t buffer_frames,sample_rate; int32_t format;
 uint32_t guest_channels,bytes_per_sample; int32_t port_type;};
 struct Ps5AudioPort{bool closed{};}; using Ps5AudioPortHandle=std::shared_ptr<Ps5AudioPort>;
 uint64_t opens{},closes{},queued{};
 Ps5AudioPortHandle OpenPs5AudioPort(const Ps5AudioPortConfig& c){
 assert(c.sample_rate==48000 && c.buffer_frames==512);++opens;return std::make_shared<Ps5AudioPort>();}
 void ClosePs5AudioPort(Ps5AudioPortHandle& p){if(p){p->closed=true;++closes;}p.reset();}
 bool QueuePs5AudioBuffer(const Ps5AudioPortHandle& p,uint64_t a,float,uint64_t,
 bool(*read)(uint64_t,void*,size_t)){assert(!p->closed);unsigned char b;assert(read(a,&b,1));++queued;return true;}
}
''' + f'#include "{header}"\n' + r'''
int main(){
 using namespace Lsx4::Ps5Desktop;
 const auto base=reinterpret_cast<uint64_t>(memory.data());
 Lsx4::Translation::HleBridgeRequest request{}; uint64_t result{};
 auto invoke=[&](std::string_view s,std::initializer_list<uint64_t> args){
  request.integer_arguments.fill(0);std::copy(args.begin(),args.end(),request.integer_arguments.begin());
  assert(TryGuestAudioOut2Operation(s,request,result));return result;};
 auto read64=[&](uint64_t a){uint64_t v;assert(TryReadGuestBytes(a,&v,8));return v;};
 const auto param_addr=base, size_addr=base+80, ctx_addr=base+88;
 const auto workspace=base+4096, port_param=base+128, port_addr=base+200;
 assert(invoke("t5YrizufpQc",{param_addr})==0);
 auto& param=*reinterpret_cast<Audio2ContextParam*>(param_addr);
 assert(param.max_ports==256&&param.queue_depth==4&&param.grains==512&&param.flags==1);
 assert(invoke("pDmme7Bgm6E",{param_addr,size_addr})==0);
 assert(read64(size_addr)==0x10000+4*0x590);
 // Real native descriptor: object capacity is independent of physical ports.
 param.max_ports=20;param.max_objects=512;param.queue_depth=1;
 assert(invoke("pDmme7Bgm6E",{param_addr,size_addr})==0);
 assert(read64(size_addr)==0x10590);
 param.guaranteed_objects=513;
 assert(invoke("pDmme7Bgm6E",{param_addr,size_addr})==OrbisError(Audio2Invalid));
 assert(read64(size_addr)==0x10590);
 param.guaranteed_objects=0;
 assert(invoke("0x6o1VVAYSY",{param_addr,workspace,read64(size_addr),ctx_addr})==0);
 assert(g_audio2.contexts.at(read64(ctx_addr))->param.max_objects==512);
 assert(invoke("on6ZH7Abo10",{read64(ctx_addr)})==0);
 assert(invoke("t5YrizufpQc",{param_addr})==0);
 assert(invoke("pDmme7Bgm6E",{param_addr,size_addr})==0);
 assert(invoke("0x6o1VVAYSY",{param_addr,workspace,0,ctx_addr})==OrbisError(Audio2Invalid));
 assert(g_audio2.contexts.empty());
 assert(invoke("0x6o1VVAYSY",{param_addr,workspace,read64(size_addr),UINT64_MAX})==OrbisError(Audio2Invalid));
 assert(g_audio2.contexts.empty());
 assert(invoke("0x6o1VVAYSY",{param_addr,workspace,read64(size_addr),ctx_addr})==0);
 const auto ctx=read64(ctx_addr);assert(ctx>0);
 assert(invoke("xywYcRB7nbQ",{255,base+216})==0);const auto user=read64(base+216);
 Audio2PortParam pp{};pp.rate=48000;pp.format=0x200;pp.user=user;
 assert(TryWriteGuestBytes(port_param,&pp,sizeof(pp)));
 assert(invoke("JK2wamZPzwM",{0,port_param,port_addr})==OrbisError(Audio2Invalid));
 assert(invoke("JK2wamZPzwM",{ctx,port_param,UINT64_MAX})==OrbisError(Audio2Invalid));
 assert(opens==1&&closes==1&&g_audio2.ports.empty());
 assert(invoke("JK2wamZPzwM",{ctx,port_param,port_addr})==0);
 const auto port=read64(port_addr);assert(port>0&&port!=ctx);
 assert(invoke("gatEUKG+Ea4",{UINT64_MAX,base+256})==OrbisError(Audio2Invalid));
 assert(invoke("gatEUKG+Ea4",{port,base+256})==0);
 const auto state=*reinterpret_cast<Audio2PortState*>(base+256);
 assert(state.output==1&&state.channels==2&&state.volume==127&&state.flags==0);
 // Entire attribute array staged before mutating the PCM binding.
 const uint64_t pcm=base+1000;TryWriteGuestU64(base+512,pcm);
 Audio2Attribute attrs[2]{{0,0,base+512,8},{0,0,UINT64_MAX,8}};
 TryWriteGuestBytes(base+600,attrs,sizeof(attrs));
 assert(invoke("8XTArSPyWHk",{port,base+600,2})==OrbisError(Audio2Invalid));
 assert(g_audio2.ports.at(port)->pcm==0);
 assert(invoke("8XTArSPyWHk",{port,base+600,1})==0);
 assert(invoke("aII9h5nli9U",{ctx,0})==0);assert(queued==1);
 assert(invoke("R7d0F1g2qsU",{ctx,base+800,base+804})==0);
 uint32_t q{},free{};TryReadGuestBytes(base+800,&q,4);TryReadGuestBytes(base+804,&free,4);
 assert(q+free==4);
 // No partial queue publication on invalid second span.
 const uint32_t sentinel=0xdeadbeef;TryWriteGuestBytes(base+800,&sentinel,4);
 assert(invoke("R7d0F1g2qsU",{ctx,base+800,UINT64_MAX})==OrbisError(Audio2Invalid));
 TryReadGuestBytes(base+800,&q,4);assert(q==sentinel);
 const auto context=g_audio2.contexts.at(ctx);
 {std::lock_guard lock{context->mutex};context->queued=4;context->updated_us=Audio2NowUs();}
 assert(invoke("aII9h5nli9U",{ctx,0})==OrbisError(Audio2NotReady));
 {std::lock_guard lock{context->mutex};context->updated_us=100000;context->queued=4;
  Audio2Advance(*context,100000+Audio2Period(*context)*2);assert(context->queued==2);}
 assert(invoke("DImz2Ft9E2g",{base+1024,0})==0);
 const auto si=*reinterpret_cast<Audio2SpeakerInfo*>(base+1024);
 assert(si.available==3&&si.angles[0][0]==-30&&si.angles[1][0]==30);
 assert(invoke("on6ZH7Abo10",{ctx})==0);assert(context->closing);
 assert(g_audio2.contexts.empty()&&g_audio2.ports.empty()&&closes==2);
 assert(invoke("gatEUKG+Ea4",{port,base+256})==OrbisError(Audio2Invalid));
 assert(invoke("aII9h5nli9U",{ctx,1})==OrbisError(Audio2Invalid));
 assert(invoke("0x6o1VVAYSY",{param_addr,workspace,read64(size_addr),ctx_addr})==0);
 assert(read64(ctx_addr)!=ctx);
 ResetGuestAudioOut2();assert(g_audio2.contexts.empty()&&g_audio2.users.empty());
 // Object ports have their own capacity and do not consume conventional slots.
 param.max_ports=1;param.max_objects=2;
 assert(invoke("pDmme7Bgm6E",{param_addr,size_addr})==0);
 assert(invoke("0x6o1VVAYSY",{param_addr,workspace,read64(size_addr),ctx_addr})==0);
 const auto split_ctx=read64(ctx_addr);
 assert(invoke("xywYcRB7nbQ",{255,base+216})==0);
 pp.user=read64(base+216);pp.type=0x100;
 assert(TryWriteGuestBytes(port_param,&pp,sizeof(pp)));
 const auto before_objects=opens;
 assert(invoke("JK2wamZPzwM",{split_ctx,port_param,port_addr})==0);
 assert(invoke("JK2wamZPzwM",{split_ctx,port_param,port_addr})==0);
 assert(invoke("JK2wamZPzwM",{split_ctx,port_param,port_addr})==OrbisError(Audio2Full));
 assert(opens==before_objects&&g_audio2.ports.size()==2);
 pp.type=0;assert(TryWriteGuestBytes(port_param,&pp,sizeof(pp)));
 assert(invoke("JK2wamZPzwM",{split_ctx,port_param,port_addr})==0);
 assert(g_audio2.ports.size()==3);
 assert(invoke("JK2wamZPzwM",{split_ctx,port_param,port_addr})==OrbisError(Audio2Full));
 pp.type=0x200;assert(TryWriteGuestBytes(port_param,&pp,sizeof(pp)));
 assert(invoke("JK2wamZPzwM",{split_ctx,port_param,port_addr})==OrbisError(Audio2Invalid));
 ResetGuestAudioOut2();assert(g_audio2.ports.empty()&&g_audio2.contexts.empty());
 assert(!TryGuestAudioOut2Operation("unknown",request,result));
 // Deliberately bounded params prevent huge allocations/integer overflows.
 param.queue_depth=UINT32_MAX;assert(invoke("pDmme7Bgm6E",{param_addr,size_addr})==OrbisError(Audio2Invalid));
}
''')


if __name__ == '__main__':
    unittest.main()
