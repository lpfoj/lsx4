"""Real shared image credits and actual queued native fence adapter."""
import unittest
from tests import test_ps5_queued_image_cache_execution as images


class ImageLookupPressure(unittest.TestCase):
    execute=images.QueuedImages.execute

    def fixture(self):
        return images.QueuedImages().fixture()+'\n#include "'+(
            images.BASE/'gen5_image_lookup_pressure.h').as_posix()+'"\n'

    def test_pending_and_pinned_owners_never_return_credits_until_real_retirement(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();std::mutex queue;Retired retired;Cache color,depth;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);assert(p);
 constexpr auto half=Retired::MaxBytes/2;
 auto owner=color.Reserve(retired,3,17,half,Deleter{s},p);assert(owner);
 Resource r{77};owner->TransferCommitted(r,ticket);
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);color.PublishAccepted(owner);
 auto pin=color.Find(3,17,[](auto){return true;});assert(pin);owner.reset();
 assert(!Gen5EnsureImageLookupCredits(retired,color,depth,half));
 assert(!images_destroyed&&!s->polls&&s->accepted&&retired.LiveBytes()>half);
 pin.reset();assert(!Gen5EnsureImageLookupCredits(retired,color,depth,half));
 assert(s->polls==1&&s->accepted&&!images_destroyed&&!s->waits);
 s->poll=VK_SUCCESS;assert(Gen5EnsureImageLookupCredits(retired,color,depth,half));
 assert(images_destroyed==1&&!retired.LiveBytes()&&!retired.LiveOwners()&&!s->accepted&&!s->waits);
 assert(retired.BudgetLimit()==Retired::MaxBytes&&s->polls==2);
 p.native.reset();s->dead=true;
}
''')

    def test_promoted_double_lookup_releases_only_original_credit_once(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();std::mutex queue;Retired retired;Cache color,depth;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);assert(p);
 constexpr auto half=Retired::MaxBytes/2;
 auto owner=depth.Reserve(retired,3,17,half,Deleter{s},p);assert(owner);
 Resource r{77};owner->TransferCommitted(r,ticket);
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);depth.PublishAccepted(owner);
 assert(owner->Producer()->AwaitRetirement());depth.PromoteRetired(retired);
 auto pin=retired.Find(3,17,[](auto){return true;});assert(pin);owner.reset();
 assert(!Gen5EnsureImageLookupCredits(retired,color,depth,half));
 assert(!images_destroyed&&retired.LiveOwners()==1);pin.reset();
 assert(Gen5EnsureImageLookupCredits(retired,color,depth,half));
 assert(images_destroyed==1&&!retired.LiveOwners()&&!retired.LiveBytes()&&s->waits==1);
 p.native.reset();s->dead=true;
}
''')

    def test_oversize_and_external_pins_preserve_lookup_and_original_refusal(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();Retired retired;Cache color,depth;
 constexpr auto half=Retired::MaxBytes/2;
 auto old=retired.Reserve(1,17,half+1,Deleter{s});assert(old);Resource r{1};
 retired.Adopt(std::move(old),r,ticket);auto pin=retired.Find(1,17,[](auto){return true;});assert(pin);
 assert(!Gen5EnsureImageLookupCredits(retired,color,depth,0));
 assert(!Gen5EnsureImageLookupCredits(retired,color,depth,Retired::MaxBytes+1));
 assert(!Gen5EnsureImageLookupCredits(retired,color,depth,half));
 assert(!images_destroyed&&retired.LiveBytes()==half+1);
 pin.reset();assert(Gen5EnsureImageLookupCredits(retired,color,depth,half));
 assert(images_destroyed==1&&!retired.LiveBytes());s->dead=true;
}
''')


if __name__=='__main__': unittest.main()
