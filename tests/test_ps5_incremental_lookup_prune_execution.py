"""Execute real bounded housekeeping and immediate stale-consumer rejection."""
import unittest
from tests import test_ps5_queued_image_cache_execution as images
from tests import test_ps5_resident_depth_planes_execution as depth
from tests import test_ps5_local_guest_access_execution as access


class IncrementalLookupPrune(unittest.TestCase):
    execute = images.QueuedImages.execute

    def test_grouped_dynamic_tls_caches_keep_host_thread_isolation(self):
        self.execute(access.LocalGuestAccess().fixture() + r'''
#include <thread>
int main(){start();
 {std::lock_guard lock{g_runtime.mutex};assert(CacheGuestAccessLocked(base,8,1));}
 const auto before=g_guest_access_caches.last;
 std::thread other([&]{
   assert(!g_guest_access_caches.last.generation&&!g_guest_access_caches.cursor);
   assert(!HasCachedAccess(base,8,1));
   {std::lock_guard lock{g_runtime.mutex};assert(CacheGuestAccessLocked(base+4096,8,1));}
   assert(g_guest_access_caches.last.generation==before.generation);
   g_guest_access_caches.last={};g_guest_access_caches.cursor=999;
 });other.join();
 assert(g_guest_access_caches.last.generation==before.generation);
 assert(g_guest_access_caches.last.owner_token==before.owner_token);
 assert(g_guest_access_caches.cursor==1&&HasFastCachedAccess(base,8,1));
 assert(g_ps5_immutable_pages.Disable());
}
''')

    def test_unvisited_queued_and_retired_entries_never_grant_stale_authority(self):
        fixture = images.QueuedImages().fixture().replace('Retired,Native,1>', 'Retired,Native,4>')
        self.execute(fixture + r'''
int main(){auto s=std::make_shared<State>();std::mutex queue;Retired retired;Cache cache;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);assert(p);
 auto a=cache.Reserve(retired,3,17,1024,Deleter{s},p,false);
 auto b=cache.Reserve(retired,4,17,1024,Deleter{s},p,false);assert(a&&b);
 auto tb=ticket;tb.version=10;Resource ra{77},rb{78};
 a->TransferCommitted(ra,ticket);b->TransferCommitted(rb,tb);
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);
 cache.PublishAccepted(a);cache.PublishAccepted(b);
 unsigned calls{};bool stale{};auto live=[&](auto t){++calls;return !stale||t.version!=10;};
 auto held=cache.Find(4,17,live);assert(held);calls=0;
 cache.PruneSome(live);assert(calls==1); // slot0 only; slot1 remains listed.
 stale=true;calls=0;cache.PruneSome(live,0);assert(!calls);
 assert(!cache.Find(4,17,live)); // MUST reject before its prune turn.
 assert(retired.LiveOwners()==2&&!images_destroyed&&!s->waits);
 assert(cache.Find(3,17,live));
 calls=0;cache.PruneSome(live,10000);assert(calls<=4);
 cache.ClearLookup();a.reset();assert(images_destroyed==1&&s->waits==1);
 b.reset();assert(images_destroyed==1&&retired.LiveOwners()==1);held.reset();
 assert(images_destroyed==2&&!retired.LiveOwners());p.native.reset();
 // Retired images have the same consumer check and exact original credits.
 auto r0=retired.Reserve(5,17,1024,Deleter{s});Resource x{79};retired.Adopt(std::move(r0),x,ticket);
 auto r1=retired.Reserve(6,17,1024,Deleter{s});Resource y{80};retired.Adopt(std::move(r1),y,tb);
 stale=false;auto keep=retired.Find(6,17,live);assert(keep);calls=0;
 retired.PruneSome(live);assert(calls==1);stale=true;
 assert(!retired.Find(6,17,live));assert(retired.LiveOwners()==2);
 retired.ClearLookup();assert(retired.LiveOwners()==1);keep.reset();
 assert(!retired.LiveOwners()&&images_destroyed==4);s->dead=true;
}
''')

    def test_unvisited_depth_planes_still_validate_each_real_ticket_and_keep_pins(self):
        self.execute(depth.ResidentDepthPlanes().fixture() + r'''
int main(){auto s=std::make_shared<State>();std::mutex queue;Retired retired;Cache cache;Planes planes;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);assert(p);
 auto owner=cache.Reserve(retired,key,17,1024,Deleter{s},p,false);Resource r{77};
 owner->TransferCommitted(r,tickets);assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);
 cache.PublishAccepted(owner);planes.Publish(owner,17);
 unsigned calls{};bool stale{};auto live=[&](auto){++calls;return !stale;};
 auto held=planes.FindPlane(key,1,17,live);assert(held);
 calls=0;planes.PruneSome(live);assert(calls==3); // slot0 retained, next cursor1.
 stale=true;calls=0;planes.PruneSome(live);assert(!calls); // slot1 empty.
 assert(!planes.FindPlane(key,0,17,live)&&!planes.FindPlane(key,1,17,live));
 assert(!planes.FindExpandedMetadata(key,17,live));
 assert(!planes.FindSampledPlane(17,[](auto&,auto&){return 1u;},live));
 calls=0;planes.PruneSome(live,10000);assert(calls==3);
 cache.ClearLookup();owner.reset();assert(!images_destroyed&&retired.LiveOwners()==1);
 held.reset();assert(images_destroyed==1&&s->waits==1&&!retired.LiveOwners());
 p.native.reset();s->dead=true;
}
''')


if __name__ == '__main__':
    unittest.main()
