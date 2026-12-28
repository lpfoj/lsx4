"""Reference-style ordered housekeeping, with each original retirement proof."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_completion_recycling_execution as completion

ROOT=Path(__file__).resolve().parents[1]
HEADER=ROOT/'src/executor/ps5_desktop/gen5_oldest_ready_reap.h'


class OldestReadyReap(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute

    def renderer(self):
        cpp=completion.CompletionRecycling().renderer()
        cpp=cpp.replace('struct Presenter {','struct Presenter {bool reference_combat_flow=true;',1)
        return '#define LSX4_PS5_OLDEST_READY_POLL 1\n#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+HEADER.as_posix()+'"\n'+cpp

    def test_production_admission_polls_pending_oldest_once_and_never_infers_other_retirement(self):
        completion.CompletionRecycling().execute(self.renderer()+r'''
int main(){Presenter p;p.queued_completion_recycling=true;
 auto a=add(p,200),b=add(p,202),c=add(p,204);b->signaled=true;
 assert(EnsureGen5QueuedDrawCredits(p,1,0));
 assert(a->polls==1&&!b->polls&&!c->polls&&!p.queued_completion_reaps&&owners==6);
 a->signaled=true;assert(EnsureGen5QueuedDrawCredits(p,1,0));
 assert(a->polls==2&&b->polls==1&&c->polls==1&&p.queued_completion_reaps==2);
 assert(owners==2&&!a->waits&&!b->waits&&!c->waits);
 // Pressure retains the original oldest REAL wait, not a guessed timeline.
 assert(EnsureGen5QueuedDrawCredits(p,16,0)&&c->waits==1&&!owners&&!p.queued_draw_count);
 assert(p.queued_pressure_waits==1);
}
''')

    def test_unselected_route_and_device_loss_keep_the_original_verdict(self):
        completion.CompletionRecycling().execute(self.renderer()+r'''
int main(){Presenter p;p.queued_completion_recycling=true;p.reference_combat_flow=false;
 auto a=add(p,200),b=add(p,202);b->signaled=true;
 assert(EnsureGen5QueuedDrawCredits(p,1,0)&&p.queued_completion_reaps==1&&owners==2);
 assert(a->polls==1&&b->polls==1&&!a->waits&&!b->waits);
 p.reference_combat_flow=true;a->poll_lost=true;
 assert(!EnsureGen5QueuedDrawCredits(p,1,0)&&p.permanently_failed);
 assert(DrainGen5QueuedDrawCohorts(p)&&!owners&&!cache_returns);
 assert(p.readonly_buffer_allocations.closes>=1);
}
''')

    def test_validates_all_owners_before_any_poll_and_orders_reused_slots_by_sequence(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+HEADER.as_posix()+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
struct C{bool occupied{};unsigned sequence{};bool valid{},ready{};};
int main(){std::array<C,4>c{{{true,4,true,true},{true,1,true,false},{true,3,true,true},{true,2,true,true}}};
 unsigned checks{},polls{},reaps{};auto valid=[&](auto&v){++checks;return v.valid;};
 auto poll=[&](auto&v){++polls;return v.ready;};auto reap=[&](auto&v){++reaps;v.occupied=false;return true;};
 assert(Gen5ReapOldestReady(c,valid,poll,reap)&&checks==4&&polls==1&&!reaps);
 c[0].valid=false;checks=polls=0;
 assert(!Gen5ReapOldestReady(c,valid,poll,reap)&&!polls&&!reaps);
 c[0].valid=true;c[1].ready=true;checks=polls=0;
 assert(Gen5ReapOldestReady(c,valid,poll,reap)&&checks==4&&polls==4&&reaps==4);
 c={{{true,1,true,true},{true,1,true,true},{},{}}};checks=polls=reaps=0;
 assert(!Gen5ReapOldestReady(c,valid,poll,reap)&&checks==2&&!polls&&!reaps);
}
''')


if __name__=='__main__':unittest.main()
