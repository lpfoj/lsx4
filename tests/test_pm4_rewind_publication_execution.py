"""Execute the production REWIND publication reader against late guest writes."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from tests.test_pm4_host_completion_order_execution import extract
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'funnel-arm/src/video_core/amdgpu/liverpool.cpp'


class RewindPublication(unittest.TestCase):
    def test_late_publication_and_transactional_suffix(self):
        body = extract(SOURCE.read_text(), 'bool Liverpool::RefreshRewindAtEncounter(')
        code = r'''
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <limits>
#include <span>
#include <stdexcept>
#include <vector>
using u32=uint32_t; using VAddr=uint64_t;
void require(bool b){if(!b)throw std::runtime_error("REWIND publication contract");}
struct Liverpool {
    std::vector<u32> guest;
    VAddr guest_base=0x120000;
    bool readable=true, fail_suffix=false, unpublish_suffix=false, change_header=false;
    mutable unsigned reads=0;
    bool CopyGuestPm4Words(VAddr address,u32 words,std::vector<u32>& out) const {
        ++reads;
        if(!readable || (fail_suffix && words>2) || address<guest_base ||
           (address-guest_base)%4 || (address-guest_base)/4+words>guest.size())return false;
        auto offset=(address-guest_base)/4;
        out.assign(guest.begin()+offset,guest.begin()+offset+words);
        if(words>2 && unpublish_suffix)out[1]&=0x7fffffff;
        if(change_header)out[0]^=0x100;
        return true;
    }
    bool RefreshRewindAtEncounter(VAddr,VAddr,std::span<const u32>,std::vector<u32>&,bool&)const;
};
''' + body + r'''
int main(){
    constexpr u32 rewind=0xc0005900, valid=0x80000000;
    Liverpool p;
    std::vector<u32> owned={0xc0001000,0,rewind,0,0xc0001000,77,0x55,0xaa};
    p.guest=owned;
    auto base=reinterpret_cast<VAddr>(owned.data());
    auto tail=std::span<const u32>(owned).subspan(2,4);
    auto before=owned;bool ready=true;
    // Pending publication must yield without modifying a single owned byte.
    for(int i=0;i<10;++i){
        require(p.RefreshRewindAtEncounter(p.guest_base,base,tail,owned,ready));
        require(!ready && owned==before);
    }
    // CPU fills new payload then publishes valid, without another submission.
    p.guest[5]=12345;p.guest[3]=valid;
    require(p.RefreshRewindAtEncounter(p.guest_base,base,tail,owned,ready));
    require(ready && owned[3]==valid && owned[5]==12345);
    require(owned[0]==before[0] && owned[1]==before[1] && owned[6]==0x55 && owned[7]==0xaa);
    // Rollback publication/short or unmapped reads cannot partially install a suffix.
    owned=before;tail=std::span<const u32>(owned).subspan(2,4);base=reinterpret_cast<VAddr>(owned.data());
    p.fail_suffix=true;
    require(!p.RefreshRewindAtEncounter(p.guest_base,base,tail,owned,ready));
    require(!ready && owned==before);p.fail_suffix=false;
    p.unpublish_suffix=true;
    require(!p.RefreshRewindAtEncounter(p.guest_base,base,tail,owned,ready));
    require(!ready && owned==before);p.unpublish_suffix=false;
    p.change_header=true;
    require(!p.RefreshRewindAtEncounter(p.guest_base,base,tail,owned,ready));
    require(!ready && owned==before);p.change_header=false;
    p.readable=false;
    require(!p.RefreshRewindAtEncounter(p.guest_base,base,tail,owned,ready));
    require(!ready && owned==before);p.readable=true;
    // Bad address arithmetic, packet size/shape or unrelated destination is rejected.
    require(!p.RefreshRewindAtEncounter((1ull<<40)-8,base,tail,owned,ready));
    require(!p.RefreshRewindAtEncounter(0,base,tail,owned,ready));
    require(!p.RefreshRewindAtEncounter(p.guest_base,base+12,tail,owned,ready));
    require(!p.RefreshRewindAtEncounter(p.guest_base,base,tail.first(1),owned,ready));
    std::vector<u32> other=owned;
    require(!p.RefreshRewindAtEncounter(p.guest_base,base,tail,other,ready));
    owned[2]=0xc0015900;
    require(!p.RefreshRewindAtEncounter(p.guest_base,base,tail,owned,ready));
    owned[2]=0xc0001000;
    require(!p.RefreshRewindAtEncounter(p.guest_base,base,tail,owned,ready));
    owned[2]=rewind;
    // Legacy live stream is observed but never written by the host.
    std::vector<u32> empty;
    auto guest_before=p.guest;
    require(p.RefreshRewindAtEncounter(p.guest_base,base,tail,empty,ready));
    require(ready && p.guest==guest_before && owned==before && empty.empty());
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-rewind-') as tmp:
            path = Path(tmp)
            src, exe = path/'test.cpp', path/('test.exe' if os.name == 'nt' else 'test')
            src.write_text(code)
            cmd, env, msvc = compiler_command()
            cmd += ([str(src), '/Fe:'+str(exe), '/Fo:'+str(path/'test.obj')] if msvc
                    else [str(src), '-o', str(exe)])
            run = subprocess.run(cmd, cwd=path, env=env, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout+run.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
            self.assertEqual(run.returncode, 0, run.stdout+run.stderr)

    def test_both_engines_refresh_and_discard_stale_parse_plans(self):
        source = SOURCE.read_text()
        for signature, logical, stream, owned, yielder, words in [
            ('Liverpool::Task Liverpool::ProcessGraphics(', 'logical_dcb_base', 'dcb', 'owned_dcb', 'YIELD_GFX();', 'packet_words'),
            ('Liverpool::Task Liverpool::ProcessCompute(', 'logical_acb_base', 'acb', 'owned_acb', 'YIELD_ASC(vqid);', 'packet_total_words'),
        ]:
            function = extract(source, signature)
            rewind = extract(function, 'case PM4ItOpcode::Rewind:')
            self.assertIn(f'{words} != sizeof(PM4CmdRewind) / sizeof(u32)', rewind)
            self.assertIn(f'RefreshRewindAtEncounter({logical}, base_addr, {stream}, {owned},', rewind)
            for text in ('!state->abort', '!IsRendererTerminal()', 'descriptor_plan.reset();',
                         'descriptor_candidate.reset();', 'state->submit_snapshots.clear();', yielder):
                self.assertIn(text, rewind)
            self.assertNotIn('completion_writes.clear', rewind)
            self.assertNotIn('valid =', rewind)


if __name__ == '__main__':
    unittest.main()
