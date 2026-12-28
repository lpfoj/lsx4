"""Owned DMA snapshots: real capture/write/adapter code; no guessed guest epoch."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_sampled_source_window_execution as window

ROOT=Path(__file__).resolve().parents[1]
N=ROOT/'src/executor/ps5_desktop'


class CapturedSnapshotProof(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute

    def snapshot(self):
        text=(N/'runtime_api.cpp').read_text()
        return '#define __ANDROID__ 1\n#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+(
            N/'gen5_captured_snapshot_content_proof.h').as_posix()+'"\n'+r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstring>
#include <optional>
#include <ranges>
#include <vector>
#include <thread>
using namespace Lsx4::Ps5Desktop;
Gen5CapturedSnapshotStatistics g_ps5_captured_snapshot_stats;
std::atomic<uint64_t> g_ps5_captured_snapshot_version{1};
struct {std::atomic<uint64_t>ranges{},snapshots{};}g_ps5_readback_batch;
constexpr unsigned LSX4_PS5_GUEST_READ=1;
alignas(4096) std::array<uint8_t,32768> memory{};
const uint64_t A=reinterpret_cast<uint64_t>(memory.data());
uint64_t readable_begin=A,readable_end=A+memory.size();
bool CopyGuestBytes(uint64_t a,void*d,const void*s,size_t n,unsigned){
 if(a<readable_begin||a>readable_end||n>readable_end-a)return false;
 memcpy(d,s,n);return true;}
'''+support.block(text,'struct ActiveSubmitResourceSnapshot {')+';\n'

    def test_exact_capture_hit_and_same_pointer_write_invalidates_before_comparison(self):
        self.execute(self.snapshot()+r'''
int main(){ActiveSubmitResourceSnapshot s;s.content_proof_enabled=true;
 memory[17]=9;assert(s.Capture(A+13,100));assert(s.ranges.size()==1&&s.ranges[0].bytes.size()==4096);
 std::array<uint8_t,100> expected{};memcpy(expected.data(),memory.data()+13,100);
 Gen5MemoryContentProof p;assert(*s.CompareCaptured(A+13,expected,p));
 auto version=p.captured_version;auto pointer=p.captured_source;
 for(unsigned i=0;i<1000;++i)assert(*s.CompareCaptured(A+13,expected,p));
 assert(g_ps5_captured_snapshot_stats.comparisons==1&&g_ps5_captured_snapshot_stats.hits==1000);
 uint8_t changed=7;s.ObserveWrite(A+17,&changed,1);
 assert(s.ranges[0].bytes.data()+13==pointer&&s.ranges[0].content_version!=version);
 assert(!*s.CompareCaptured(A+13,expected,p)&&!p.captured_version);
 expected[4]=changed;assert(*s.CompareCaptured(A+13,expected,p));
 auto before=p.captured_version;s.ObserveWrite(A+8192,&changed,1);
 assert(*s.CompareCaptured(A+13,expected,p)&&p.captured_version==before);
 assert(g_ps5_captured_snapshot_stats.writes==1);
}
''')

    def test_union_recapture_partial_page_failure_and_new_snapshot_cannot_reuse_old_proof(self):
        self.execute(self.snapshot()+r'''
int main(){ActiveSubmitResourceSnapshot s;s.content_proof_enabled=true;Gen5MemoryContentProof p;
 std::array<uint8_t,128> expected{};assert(s.Capture(A+64,expected.size()));
 assert(*s.CompareCaptured(A+64,expected,p));auto old=p.captured_version;
 memory[65]=4;assert(s.Capture(A+4096,4096));assert(s.ranges.size()==1);
 assert(s.ranges[0].bytes.size()==8192&&s.ranges[0].content_version!=old);
 assert(!*s.CompareCaptured(A+64,expected,p));expected[1]=4;
 assert(*s.CompareCaptured(A+64,expected,p));old=p.captured_version;
 ActiveSubmitResourceSnapshot other;other.content_proof_enabled=true;assert(other.Capture(A+64,128));
 assert(*other.CompareCaptured(A+64,expected,p)&&p.captured_version!=old);
 readable_begin=A+100;readable_end=A+200;ActiveSubmitResourceSnapshot partial;partial.content_proof_enabled=true;
 assert(partial.Capture(A+100,100)&&partial.ranges[0].address==A+100&&partial.ranges[0].bytes.size()==100);
 assert(!partial.CompareCaptured(A+99,std::span(expected).first(2),p));
 assert(!partial.Capture(A+99,1));assert(partial.Capture(A,0));assert(!partial.Capture(UINT64_MAX-2,4));
}
''')

    def test_exact_source_expected_and_version_identity_are_all_required_and_off_is_legacy(self):
        self.execute(self.snapshot()+r'''
int main(){std::array<uint8_t,32>a{},b{},e{},f{};Gen5MemoryContentProof p;unsigned calls{};
 auto compare=[&](auto x,auto y){++calls;return !memcmp(x.data(),y.data(),x.size());};
 auto check=[&](uint64_t addr,auto&src,uint64_t v,auto&dst){return CompareGen5CapturedSnapshot(
  addr,std::span<const uint8_t>(src),v,std::span<const uint8_t>(dst),p,compare,g_ps5_captured_snapshot_stats);};
 assert(check(A,a,1,e)&&check(A,a,1,e)&&calls==1);
 assert(check(A,b,1,e)&&calls==2);assert(check(A,b,1,f)&&calls==3);
 assert(check(A+1,b,1,f)&&calls==4);assert(check(A+1,b,2,f)&&calls==5);
 p.session=7;assert(check(A+1,b,2,f)&&calls==6&&!p.session);
 p.gpu_gate=&a;assert(check(A+1,b,2,f)&&calls==7&&!p.gpu_gate);
 assert(check(A+1,b,0,f)&&check(A+1,b,0,f)&&calls==9&&!p.captured_version);
 assert(!check(0,b,3,f)&&!p.captured_version);assert(!check(UINT64_MAX-7,b,3,f));
 b[0]=1;assert(!check(A,b,4,f)&&!p.captured_version);
 ActiveSubmitResourceSnapshot s;assert(s.Capture(A,4096));
 assert(!s.CompareCaptured(A,e,p)&&s.ranges[0].content_version==0);
}
''')

    def test_unique_versions_are_global_concurrent_and_saturate_without_aba(self):
        self.execute(self.snapshot()+r'''
int main(){std::atomic<uint64_t> counter{1};std::array<uint64_t,4096> ids{};
 std::array<std::thread,4> threads;for(size_t t=0;t<4;++t)threads[t]=std::thread([&,t]{
  for(size_t i=t;i<ids.size();i+=4)ids[i]=NextGen5CapturedVersion(counter);});
 for(auto&t:threads)t.join();std::ranges::sort(ids);
 for(size_t i=0;i<ids.size();++i)assert(ids[i]==i+1);
 counter=UINT64_MAX-1;assert(NextGen5CapturedVersion(counter)==UINT64_MAX-1);
 for(unsigned i=0;i<100;++i)assert(NextGen5CapturedVersion(counter)==0&&counter==UINT64_MAX);
}
''')

    def adapter(self):
        code=window.SampledSourceWindow().runtime()
        start=code.index('struct Capture:CapturedProofUnavailable{')
        end=code.index('Capture*g_active_submit_resource_snapshot',start)
        text=(N/'runtime_api.cpp').read_text()
        real=self.snapshot().split('using namespace Lsx4::Ps5Desktop;\n',1)[1]
        real=real.replace('constexpr unsigned LSX4_PS5_GUEST_READ=1;\n','')
        real=real.replace('memory{}','snapshot_memory{}').replace('memory.data()','snapshot_memory.data()').replace('memory.size()','snapshot_memory.size()')


        real=real[:real.index('alignas(4096)')]+r'''
bool CopyGuestBytes(uint64_t a,void*d,const void*s,size_t n,unsigned){
 if(a<base||a>base+data.size()||n>base+data.size()-a)return false;
 memcpy(d,s,n);return true;}
'''+support.block(text,'struct ActiveSubmitResourceSnapshot {').replace(
            '#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)','#if 1')+';\nusing Capture=ActiveSubmitResourceSnapshot;\n'
        code=code[:start]+real+code[end:]
        code=code.replace('bool Ps5CapturedSnapshotProofSelected(){return false;}','bool Ps5CapturedSnapshotProofSelected(){return true;}')
        code=code.replace('bool CurrentGpuVersionOverlaps(uint64_t,size_t)const{return false;}',
                          'bool overlap{};bool CurrentGpuVersionOverlaps(uint64_t,size_t)const{return overlap;}')

        code=code.replace('Gen5CapturedSnapshotStatistics g_ps5_captured_snapshot_stats;','',1)
        return code

    def test_real_full_and_window_adapters_admit_whole_parent_and_fresh_upload_refuses(self):
        self.execute(self.adapter()+r'''
int main(){Model m;begin(m);GpuGuestMemoryContext c;Capture s;s.content_proof_enabled=true;
 assert(s.Capture(base,16384));g_active_submit_resource_snapshot=&s;
 Gen5MemoryContentProof full,window;auto slice=expected(16384).subspan(8192,4096);
 assert(c.CompareRetained(&c,base,expected(16384),full));
 assert(c.CompareRetainedWindow(&c,base,16384,8192,slice,window));
 assert(c.CompareRetained(&c,base,expected(16384),full));
 assert(c.CompareRetainedWindow(&c,base,16384,8192,slice,window));
 assert(g_ps5_captured_snapshot_stats.comparisons==2&&g_ps5_captured_snapshot_stats.hits==2);
 assert(g_runtime.mappings.EraseExact(base,data.size(),true)==1);auto calls=g_ps5_captured_snapshot_stats.captured_calls.load();
 assert(!c.CompareRetainedWindow(&c,base,16384,8192,slice,window));
 assert(!c.CompareRetained(&c,base,expected(16384),full));
 assert(g_ps5_captured_snapshot_stats.captured_calls==calls);
 g_runtime.mappings.Insert({base,data.size(),3,"replacement",true});
 assert(!c.CompareRetainedWindow(&c,base,16384,8192,slice,window));
 GpuGuestMemoryContext replacement;g_ps5_gpu_outputs.overlap=true;
 assert(!replacement.CompareRetainedWindow(&replacement,base,16384,8192,slice,window));
 g_ps5_gpu_outputs.overlap=false;fresh_upload_enabled=true;
 assert(!replacement.CompareRetained<true>(&replacement,base,expected(16384),full)&&!full.captured_version);
 assert(!replacement.CompareRetainedWindow<true>(&replacement,base,16384,8192,slice,window)&&!window.captured_version);
 uint8_t changed=4;s.ObserveWrite(base+8192,&changed,1);
 assert(!replacement.CompareRetainedWindow(&replacement,base,16384,8192,slice,window));
 assert(g_ps5_immutable_pages.Disable());}
''')

    def test_selector_is_strict_title_parent_scoped_default_off_and_latched(self):
        text=(N/'runtime_api.cpp').read_text()
        selector=support.block(text,'bool Ps5CapturedSnapshotProofSelected()')
        for title,parent,marker,expected in [('PPSA28997',1,1,1),('PPSA28997',0,1,0),
                ('PPSA28997',1,0,0),('PPSA02929',1,1,0)]:
            self.execute(r'''
#include <atomic>
#include <cassert>
#include <string>
std::atomic<bool>g_ps5_marker_title_ready{};std::string g_ps5_marker_title;
bool parent,marker;
namespace Lsx4::Ps5Desktop{bool Ps5TitleScopedDiagnosticEnabled(const char*n){
 return std::string(n)=="diag-ps5-resident-attachment-flow-scoped"?parent:marker;}}
'''+selector+'\nint main(){assert(!Ps5CapturedSnapshotProofSelected());g_ps5_marker_title="'+title+
            '";parent='+str(parent)+';marker='+str(marker)+';g_ps5_marker_title_ready=true;'+
            'assert(Ps5CapturedSnapshotProofSelected()=='+str(expected)+');parent=false;marker=false;'+
            'assert(Ps5CapturedSnapshotProofSelected()=='+str(expected)+');}\n')
        self.assertIn('snapshot_.content_proof_enabled=Ps5CapturedSnapshotProofSelected();',text)
        self.assertEqual(text.count('range.content_version=Lsx4::Ps5Desktop::NextGen5CapturedVersion'),1)


if __name__=='__main__':unittest.main()
