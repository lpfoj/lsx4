"""Attribute terminal first exclusions without changing content authority."""
import hashlib
import json
from pathlib import Path
import unittest
from tests import test_ps5_amm_immutable_page_watch_execution as base


def reverse_runtime_origins(source):
    changes = [
        ('    if (!g_ps5_immutable_pages.ExposeVirtual(address, bytes,\n'
         '            Lsx4::Ps5Desktop::AmmImmutablePageWatch::ExposureReason::RetiredMapping)) return false;',
         '    if (!g_ps5_immutable_pages.ExposeVirtual(address, bytes)) return false;'),
        ('                     const std::uint32_t access\n'
         '#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)\n'
         '                     , Lsx4::Ps5Desktop::AmmImmutablePageWatch::ExposureReason reason =\n'
         '                         Lsx4::Ps5Desktop::AmmImmutablePageWatch::ExposureReason::Unknown\n'
         '#endif\n                     ) {',
         '                     const std::uint32_t access) {'),
        ('!g_ps5_immutable_pages.ExposeVirtual(address, byte_count, reason)) return false;',
         '!g_ps5_immutable_pages.ExposeVirtual(address, byte_count)) return false;'),
        (': HasAccessLocked(guest_address, size, protection,\n'
         '            Lsx4::Ps5Desktop::AmmImmutablePageWatch::ExposureReason::FexBorrowedPointer);',
         ': HasAccessLocked(guest_address, size, protection);'),
        ('                    LSX4_PS5_GUEST_READ | LSX4_PS5_GUEST_WRITE\n'
         '#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)\n'
         '                    , Lsx4::Ps5Desktop::AmmImmutablePageWatch::ExposureReason::FexEntryStack\n'
         '#endif\n                    )) {',
         '                    LSX4_PS5_GUEST_READ | LSX4_PS5_GUEST_WRITE)) {'),
    ]
    for new, old in changes:
        new, old = new.encode(), old.encode()
        assert source.count(new) == 1
        source = source.replace(new, old)
    return source


class ExclusionOrigins(unittest.TestCase):
    execute = base.ImmutablePhysicalPages.execute

    def test_causes_count_first_exclusion_only_and_never_change_protection(self):
        self.execute(base.PREAMBLE + r'''
int main(){Watch w;Model m;start(w,m);views(w);using R=Watch::ExposureReason;
 assert(w.ExposeVirtual(base,4096,R::FexBorrowedPointer));
 assert(w.ExposeVirtual(base,4096,R::GpuOutput));
 assert(w.ExposeVirtual(base+4096,4096,R::FexEntryStack));
 assert(w.ExposeVirtual(base+8192,4096,R::RetiredMapping));
 assert(w.RelinquishVirtual(base+12288,4096));
 assert(w.ExposePhysical(16384,4096));
 assert(w.ExposePhysical(20480,4096,static_cast<R>(255)));
 assert(w.stats.initial_exclusions==6&&m.calls==0);
 for(unsigned i=0;i<6;++i)assert(w.stats.exclusion_origins[i]==1);
 Gen5MemoryContentProof p;
 assert(!w.Compare(base,expected(),p).has_value());assert(w.stats.refused_excluded==1);
 assert(w.Disable());}
''')

    def test_fault_and_existing_protection_release_are_not_initial_exclusions(self):
        self.execute(base.PREAMBLE + r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
 assert(w.Compare(base,expected(),p)==true);assert(w.HandleWriteFault(base));
 assert(w.ExposeVirtual(base,4096,Watch::ExposureReason::FexBorrowedPointer));
 assert(w.stats.initial_exclusions==0&&w.stats.invalidated_pages==1);
 for(auto&n:w.stats.exclusion_origins)assert(n==0);
 assert(w.Disable());}
''')

    def test_amm_ps4_tokens_equal_exact_immediate_r68_source(self):
        from tests.test_ps5_gpu_content_ps4_isolation_execution import GpuContentPs4Isolation
        root=Path(__file__).resolve().parents[1]
        rel='src/executor/ps5_desktop/amm_runtime_memory.inl'
        current=(root/rel).read_bytes()
        new=(b'        if (!g_ps5_immutable_pages.ExposeVirtual(address, byte_count,\n'
             b'                Lsx4::Ps5Desktop::AmmImmutablePageWatch::ExposureReason::RetiredMapping)) return Busy;')
        old=b'        if (!g_ps5_immutable_pages.ExposeVirtual(address, byte_count)) return Busy;'
        self.assertEqual(current.count(new),1)
        before=current.replace(new,old)
        inputs=json.loads(Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-sons-r68-20261028/source-inputs-after.json').read_text())
        self.assertEqual(hashlib.sha256(before).hexdigest(),inputs[rel])
        pp=GpuContentPs4Isolation()
        self.assertEqual(pp.preprocess(before.decode()),pp.preprocess(current.decode()))


if __name__=='__main__':unittest.main()
