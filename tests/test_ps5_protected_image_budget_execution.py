"""Real protected-image credits, pinned ownership and empty-only configuration."""
import unittest
from tests import test_ps5_graphics_pipeline_bundle_cache_execution as compiler


class ProtectedImageBudget(unittest.TestCase):
    execute = compiler.GraphicsPipelineBundleCache.execute

    def test_live_credits_default_and_configured_limits(self):
        self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#include "gen5_protected_sampled_cache.h"
#include <cassert>
#include <array>
#include <cstdint>
using namespace Lsx4::Ps5Desktop;
struct Delete { void operator()(unsigned&) const {} };
using Cache=Gen5ProtectedSampledCache<unsigned,unsigned,Delete>;
int main(){
 constexpr size_t MiB=1024u*1024u;
 Cache cache;assert(cache.BudgetLimit()==64u*MiB);
 assert(!cache.SetEmptyBudgetLimit(0)&&!cache.SetEmptyBudgetLimit(128u*MiB+1));
 assert(!cache.Reserve(1,1,64u*MiB+1,{}));
 auto first=cache.Reserve(1,1,40u*MiB,{});assert(first);
 assert(!cache.Reserve(2,1,25u*MiB,{}));
 assert(!cache.SetEmptyBudgetLimit(128u*MiB));
 assert(cache.LiveOwners()==1&&cache.LiveBytes()==40u*MiB);
 auto pin=first;first.reset();
 assert(cache.LiveBytes()==40u*MiB&&!cache.SetEmptyBudgetLimit(128u*MiB));
 pin.reset();assert(!cache.LiveOwners()&&!cache.LiveBytes());
 assert(cache.SetEmptyBudgetLimit(128u*MiB));
 auto a=cache.Reserve(1,1,64u*MiB,{}),b=cache.Reserve(2,1,64u*MiB,{});
 assert(a&&b&&!cache.Reserve(3,1,1,{}));
 assert(cache.LiveBytes()==128u*MiB&&!cache.SetEmptyBudgetLimit(64u*MiB));
 a.reset();b.reset();assert(!cache.LiveBytes());
 std::array<Cache::Reservation,64> owners;
 for(auto& owner:owners){owner=cache.Reserve(1,1,1,{});assert(owner);}
 assert(cache.LiveOwners()==64&&!cache.Reserve(2,1,1,{}));
 for(auto& owner:owners)owner.reset();
 assert(!cache.LiveOwners()&&cache.SetEmptyBudgetLimit(64u*MiB));
 assert(cache.BudgetLimit()==64u*MiB&&!cache.Reserve(1,0,1,{}));
}
''', preamble='')


if __name__ == '__main__':
    unittest.main()
