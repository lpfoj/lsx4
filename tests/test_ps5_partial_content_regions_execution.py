"""Reuse equal clean pages without ever rearming a dirty or exposed page."""
import unittest
from tests import test_ps5_amm_immutable_page_watch_execution as base

class PartialContentRegions(unittest.TestCase):
    execute=base.ImmutablePhysicalPages.execute

    def test_mixed_value_keeps_exact_dirty_compare_and_never_rearms(self):
        self.execute(base.PREAMBLE+r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
 size_t bytes=0,calls=0;
 auto compare=[&](uint64_t a,std::span<const uint8_t> e){bytes+=e.size();++calls;return !memcmp((void*)a,e.data(),e.size());};
 assert(w.CompareRegions(base,expected(16384),p,compare)==true);
 assert(bytes==16384&&calls==1&&p.session);
 assert(w.HandleWriteFault(base+4096));auto protections=m.calls;
 bytes=calls=0;assert(w.CompareRegions(base,expected(16384),p,compare)==true);
 assert(bytes==4096&&calls==1&&m.calls==protections&&w.region_stats.skipped_bytes==12288);
 data[4096+7]=1;assert(w.CompareRegions(base,expected(16384),p,compare)==false);
 assert(!p.session&&m.calls==protections);
 bytes=calls=0;assert(w.CompareRegions(base,expected(16384),p,compare)==false);
 assert(bytes==16384&&calls==1&&m.calls==protections);
 Gen5MemoryContentProof legacy;assert(!w.Compare(base,expected(16384),legacy).has_value());
 assert(w.Disable());}
''')

    def test_invalidation_during_dirty_read_returns_original_fallback(self):
        self.execute(base.PREAMBLE+r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
 auto exact=[](uint64_t a,std::span<const uint8_t> e){return !memcmp((void*)a,e.data(),e.size());};
 assert(w.CompareRegions(base,expected(16384),p,exact)==true);
 assert(w.HandleWriteFault(base+4096));bool injected=false;
 auto racing=[&](uint64_t a,std::span<const uint8_t> e){
  if(!injected){injected=true;assert(w.HandleWriteFault(base));data[0]=9;}
  return exact(a,e);};
 assert(!w.CompareRegions(base,expected(16384),p,racing).has_value());
 assert(injected&&!p.session&&w.region_stats.invalidations==1);
 assert(!exact(base,expected(16384))); // Original complete reader sees the write.
 assert(w.Disable());}
''')

    def test_exposed_page_and_new_expected_owner_require_actual_bytes(self):
        self.execute(base.PREAMBLE+r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
 assert(w.ExposeVirtual(base+4096,4096));size_t bytes=0;
 auto exact=[&](uint64_t a,std::span<const uint8_t> e){bytes+=e.size();return !memcmp((void*)a,e.data(),e.size());};
 assert(w.CompareRegions(base,expected(12288),p,exact)==true);auto protections=m.calls;
 bytes=0;assert(w.CompareRegions(base,expected(12288),p,exact)==true);
 assert(bytes==4096&&m.calls==protections);
 auto other=source;other[8000]=2;bytes=0;
 assert(w.CompareRegions(base,std::span<const uint8_t>(other.data(),12288),p,exact)==false);
 assert(bytes==12288&&!p.session&&m.calls==protections);
 assert(w.RelinquishVirtual(base,12288));data[0]=3;
 assert(w.CompareRegions(base,expected(12288),p,exact)==false);
 assert(!p.session&&w.Disable());}
''')

    def test_unaligned_first_last_pages_and_permission_gaps(self):
        self.execute(base.PREAMBLE+r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;size_t bytes=0;
 auto e=std::span<const uint8_t>(source.data()+123,8192);
 auto exact=[&](uint64_t a,std::span<const uint8_t> q){bytes+=q.size();return !memcmp((void*)a,q.data(),q.size());};
 assert(w.CompareRegions(base+123,e,p,exact)==true);assert(w.HandleWriteFault(base+8192));
 bytes=0;assert(w.CompareRegions(base+123,e,p,exact)==true);assert(bytes==123);
 data[8192+7]=1;assert(w.CompareRegions(base+123,e,p,exact)==false);
 assert(!w.CompareRegions(UINT64_MAX-1,e,p,exact).has_value());
 assert(!w.CompareRegions(base+16380,e,p,exact).has_value());
 assert(w.Disable());}
''')

if __name__=='__main__':unittest.main()
