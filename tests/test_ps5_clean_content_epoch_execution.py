"""Reuse only fully protected physical contents, never mapping generations."""
import unittest
from tests import test_ps5_amm_immutable_page_watch_execution as base
from tests import test_ps5_sampled_source_window_execution as window


class CleanContentEpoch(unittest.TestCase):
    execute=base.ImmutablePhysicalPages.execute

    def test_two_faults_cannot_restore_write_before_first_counter_and_reuse_old_proof(self):
        header=base.ROOT/'src/executor/ps5_desktop/amm_immutable_page_watch.h'
        source=header.read_text().replace('#include "gen5_memory_content_proof.h"',
            '#include "'+(header.parent/'gen5_memory_content_proof.h').as_posix()+'"')
        needle='if (prior == Arming || prior == Protected) ++stats.invalidated_pages;'
        self.assertEqual(source.count(needle),1)
        source=source.replace(needle,r'''
        if (prior == Protected && test_pause_first.exchange(false)) {
            test_primary_entered=true;
            while(!test_primary_release)std::this_thread::yield();
        }
        '''+needle)
        include='#include "'+header.as_posix()+'"'
        self.assertIn(include,base.PREAMBLE)
        preamble=base.PREAMBLE.replace(include,
            '#include <atomic>\n#include <thread>\n'
            'std::atomic<bool> test_pause_first{},test_primary_entered{},test_primary_release{};\n'+source)
        self.execute(preamble+r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
 auto exact=[](uint64_t a,std::span<const uint8_t>e){return !memcmp((void*)a,e.data(),e.size());};
 assert(w.CompareRegions(base,expected(),p,exact,true)==true&&p.cpu_all_protected);
 test_pause_first=true;
 std::thread first([&]{assert(w.HandleWriteFault(base));});
 while(!test_primary_entered)std::this_thread::yield();
 assert(w.HandleWriteFault(base));data[3]=9;
 assert(w.stats.invalidated_pages==0); // First handler has NOT incremented yet.
 assert(w.CompareRegions(base,expected(),p,exact,true)==false);
 assert(!w.region_stats.clean_epoch_hits&&!p.cpu_all_protected);
 test_primary_release=true;first.join();assert(w.stats.invalidated_pages==1);
 assert(w.Disable());}
''')

    def test_actual_clean_range_repeats_without_reads_or_rearming_and_off_stays_original(self):
        self.execute(base.PREAMBLE+r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
 size_t bytes{};
 auto exact=[&](uint64_t a,std::span<const uint8_t>e){bytes+=e.size();return !memcmp((void*)a,e.data(),e.size());};
 assert(w.CompareRegions(base,expected(16384),p,exact,true)==true);
 assert(p.cpu_all_protected&&bytes==16384);auto protection=m.calls;
 bytes=0;for(unsigned i=0;i<1000;++i)assert(w.CompareRegions(base,expected(16384),p,exact,true)==true);
 assert(!bytes&&m.calls==protection&&w.region_stats.clean_epoch_hits==1000);
 assert(w.region_stats.clean_epoch_pages==4000);
 assert(w.CompareRegions(base,expected(16384),p,exact)==true);
 assert(!p.cpu_all_protected&&w.region_stats.clean_epoch_hits==1000);
 assert(w.CompareRegions(base,expected(16384),p,exact,true)==true&&p.cpu_all_protected);
 assert(w.CompareRegions(base,expected(16384),p,exact,true)==true&&w.region_stats.clean_epoch_hits==1001);
 auto different=source;different[7]=3;
 assert(w.CompareRegions(base,std::span<const uint8_t>(different.data(),16384),p,exact,true)==false);
 assert(!p.session&&!p.cpu_all_protected&&m.calls==protection);
 assert(w.Disable());}
''')

    def test_delayed_writer_invalidates_before_write_access_and_never_recertifies_dirty(self):
        self.execute(base.PREAMBLE+r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
 size_t bytes{};
 auto exact=[&](uint64_t a,std::span<const uint8_t>e){bytes+=e.size();return !memcmp((void*)a,e.data(),e.size());};
 assert(w.CompareRegions(base,expected(16384),p,exact,true)==true&&p.cpu_all_protected);
 assert(w.CompareRegions(base,expected(16384),p,exact,true)==true&&w.region_stats.clean_epoch_hits==1);
 m.block=true;
 std::thread writer([&]{assert(w.HandleWriteFault(base+4096));data[4103]=7;});
 while(!m.entered)std::this_thread::yield();
 bytes=0;assert(w.CompareRegions(base,expected(16384),p,exact,true)==true);
 assert(bytes==4096&&!p.cpu_all_protected&&w.region_stats.clean_epoch_hits==1);
 m.release=true;writer.join();auto protection=m.calls;
 assert(w.CompareRegions(base,expected(16384),p,exact,true)==false);
 assert(!p.session&&!p.cpu_all_protected&&m.calls==protection);
 assert(w.Disable());}
''')

    def test_first_compare_invalidation_cannot_publish_an_all_clean_certificate(self):
        self.execute(base.PREAMBLE+r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;bool fault{};
 auto exact=[&](uint64_t a,std::span<const uint8_t>e){
  if(!fault){fault=true;assert(w.HandleWriteFault(base));}
  return !memcmp((void*)a,e.data(),e.size());};
 assert(w.CompareRegions(base,expected(16384),p,exact,true)==true);
 assert(p.session&&!p.cpu_all_protected);auto protection=m.calls;
 assert(w.CompareRegions(base,expected(16384),p,exact,true)==true);
 assert(!p.cpu_all_protected&&!w.region_stats.clean_epoch_hits&&m.calls==protection);
 data[7]=2;assert(w.CompareRegions(base,expected(16384),p,exact,true)==false);
 assert(w.Disable());}
''')

    def test_unrelated_invalidation_only_loses_speed_and_exposure_never_uses_mapping_epoch(self):
        self.execute(base.PREAMBLE+r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p,q;
 auto exact=[](uint64_t a,std::span<const uint8_t>e){return !memcmp((void*)a,e.data(),e.size());};
 assert(w.CompareRegions(base,expected(),p,exact,true)==true);
 assert(w.CompareRegions(base+8192,expected(),q,exact,true)==true);
 assert(w.ExposeVirtual(base+8192,4096));
 assert(w.CompareRegions(base,expected(),p,exact,true)==true&&!w.region_stats.clean_epoch_hits);
 assert(w.CompareRegions(base,expected(),p,exact,true)==true&&w.region_stats.clean_epoch_hits==1);
 assert(w.BeforeNewAlias(0,4096));views(w);data[1]=5;auto protection=m.calls;
 assert(w.CompareRegions(base,expected(),p,exact,true)==false&&!p.cpu_all_protected);
 assert(m.calls==protection&&w.Disable());
 assert(!w.CompareRegions(base,expected(),p,exact,true).has_value());}
''')

    def test_actual_runtime_still_admits_full_parent_permissions_and_current_submit_owner(self):
        self.execute(window.SampledSourceWindow().runtime()+r'''
int main(){Model m;begin(m);clean_epoch_enabled=true;GpuGuestMemoryContext c;Gen5MemoryContentProof p;
 auto slice=std::span<const uint8_t>(source.data()+8192,4096);
 assert(c.CompareRetainedWindow(&c,base,16384,8192,slice,p)&&p.cpu_all_protected);
 assert(c.CompareRetainedWindow(&c,base,16384,8192,slice,p));
 assert(g_ps5_immutable_pages.region_stats.clean_epoch_hits==1);
 {std::lock_guard l(g_runtime.mutex);
  assert(g_runtime.mappings.EraseExact(base,data.size(),true)==1);
  g_runtime.mappings.Insert({base+8192,4096,3,"narrow-replacement",true});}
 assert(!c.CompareRetainedWindow(&c,base,16384,8192,slice,p));
 assert(g_ps5_immutable_pages.region_stats.clean_epoch_hits==1);
 assert(g_ps5_immutable_pages.Disable());}
''')


if __name__=='__main__':unittest.main()
