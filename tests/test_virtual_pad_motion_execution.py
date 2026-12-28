"""Execute the real opt-in motion mapper; no simulated game progress."""
from pathlib import Path
import unittest
from test_exact_snapshot_retry_execution import ExactSnapshotRetry

ROOT = Path(__file__).resolve().parents[1]

class VirtualPadMotion(unittest.TestCase):
    def test_mapping_and_negative_paths(self):
        source = (ROOT/'funnel-arm/src/input/virtual_pad_motion.h').read_text()
        ExactSnapshotRetry.execute(self, source + r'''
#include <cassert>
#include <cstring>
struct Vec {float x,y,z;}; struct Quat {float x,y,z,w;};
struct Pad {unsigned buttons; Vec acceleration, angularVelocity; Quat orientation;};
int main(){
 Pad p{0,{2,3,4},{5,6,7},{.1f,.2f,.3f,.4f}}, before=p;
 assert(!Input::ApplyVirtualPadMotion(p,true,false,0));
 assert(std::memcmp(&p,&before,sizeof p)==0);
 p.buttons=6; before=p;
 assert(!Input::ApplyVirtualPadMotion(p,false,false,0));
 assert(std::memcmp(&p,&before,sizeof p)==0);
 assert(!Input::ApplyVirtualPadMotion(p,true,true,0));
 assert(std::memcmp(&p,&before,sizeof p)==0);
 assert(Input::ApplyVirtualPadMotion(p,true,false,0));
 assert(p.buttons==6 && p.acceleration.x==-1 && p.acceleration.y==0);
 assert(std::abs(p.orientation.z*p.orientation.z+p.orientation.w*p.orientation.w-1)<1e-6);
 assert(p.orientation.z<0 && p.angularVelocity.x==0);
 p.buttons=0x406; Input::ApplyVirtualPadMotion(p,true,false,0);
 assert(p.orientation.z>0 && p.acceleration.x==1);
 p.buttons=0x106; Input::ApplyVirtualPadMotion(p,true,false,62500);
 assert(std::abs(p.acceleration.y-2.8f)<1e-5 && std::abs(p.angularVelocity.x-6)<1e-5);
 before=p; Input::ApplyVirtualPadMotion(p,true,false,62500);
 assert(std::memcmp(&p,&before,sizeof p)==0);
 Input::ApplyVirtualPadMotion(p,true,false,187500);
 assert(p.acceleration.y< -2.79f && p.angularVelocity.x< -5.99f);
 Input::ApplyVirtualPadMotion(p,true,false,UINT64_MAX);
 assert(std::isfinite(p.acceleration.y) && std::isfinite(p.orientation.w));
 // Spray remains a normal R2 button; it must not imply shaking.
 p.buttons=0x206; Input::ApplyVirtualPadMotion(p,true,false,62500);
 assert(p.buttons==0x206 && p.angularVelocity.x==0 && p.acceleration.y==0);
 // Release the chord: a fresh neutral report is not retained/overridden.
 p={0,{0,0,0},{0,0,0},{0,0,0,1}}; before=p;
 assert(!Input::ApplyVirtualPadMotion(p,true,false,62500));
 assert(std::memcmp(&p,&before,sizeof p)==0);
}
''')

    def test_ps4_title_scope_and_no_game_writes(self):
        text = (ROOT/'funnel-arm/src/core/libraries/pad/pad.cpp').read_text()
        at = text.index('static const bool virtual_motion_requested')
        section = text[text.rfind('#if',0,at):text.index('#endif',at)]
        self.assertIn('!defined(LSX4_PS5_DESKTOP_PATH)',section)
        self.assertIn('TitleScopedOptimizationMarkerEnabled("run-diagnostic-virtual-pad-motion")',section)
        self.assertIn('engine->GetGyroPollRate()',section)
        self.assertIn('steady_clock::now().time_since_epoch()',section)
        self.assertIn('virtual_sample_time',section)
        self.assertNotIn('has_physical_sensors, states[i].time',section)
        self.assertNotIn('CUSA',section)
        self.assertIn('pData[i], virtual_motion_state, virtual_motion_requested',section)
        self.assertIn('std::scoped_lock lock(virtual_motion_mutex)',section)
        self.assertIn('if (handle == 1 && virtual_motion_requested)',section)
        self.assertIn('pData[i].timestamp = Kernel::sceKernelGetProcessTime()',text)

    def test_continuous_aim_trigger_and_clock_contract(self):
        source = (ROOT/'funnel-arm/src/input/virtual_pad_motion.h').read_text()
        ExactSnapshotRetry.execute(self, source + r'''
#include <cassert>
#include <cstring>
struct Vec {float x,y,z;}; struct Quat {float x,y,z,w;};
struct Stick {unsigned x=128,y=128;}; struct Trigger {unsigned l2{},r2{};};
struct Pad {unsigned buttons{}; Vec acceleration{},angularVelocity{};
 Quat orientation{}; Stick rightStick{}; Trigger analogButtons{};};
float norm(Vec v) {return v.x*v.x+v.y*v.y+v.z*v.z;}
int main() {
 Input::VirtualPadMotionState s;
 Pad p{}, before=p;
 assert(!Input::ApplyVirtualPadAim(p,s,true,false,0));
 assert(std::memcmp(&p,&before,sizeof p)==0);
 p.buttons=0x606; p.rightStick.x=255;
 assert(Input::ApplyVirtualPadAim(p,s,true,false,1000));
 assert(p.analogButtons.r2==255 && s.yaw==0);
 Input::ApplyVirtualPadAim(p,s,true,false,51000);
 assert(s.yaw< -0.034f && s.yaw> -0.036f && p.angularVelocity.x< -0.69f);
 assert(std::abs(p.angularVelocity.y)<1e-6f); // +90 roll maps world yaw to body X
 assert(std::abs(norm(p.acceleration)-1)<1e-5f);
 const auto q=p.orientation;
 assert(std::abs(q.x*q.x+q.y*q.y+q.z*q.z+q.w*q.w-1)<1e-5f);
 before=p; Input::ApplyVirtualPadAim(p,s,true,false,51000);
 assert(std::memcmp(&p,&before,sizeof p)==0); // repeated sample cannot integrate twice
 const float yaw=s.yaw;
 Input::ApplyVirtualPadAim(p,s,true,false,1000051000);
 assert(std::abs(s.yaw-yaw)<0.071f); // long pause does not create a huge rotation
 for (int i=1;i<100;i++) Input::ApplyVirtualPadAim(p,s,true,false,1000051000ull+i*100000);
 assert(std::abs(s.yaw+1.1f)<1e-5f && s.yaw_rate==0);
 p.rightStick={128,128}; p.buttons=0x616; // up + spray + reverse roll
 Input::ApplyVirtualPadAim(p,s,true,false,1020051000);
 assert(s.pitch>0 && p.angularVelocity.y<0);
 p.buttons|=0x800; Input::ApplyVirtualPadAim(p,s,true,false,1020151000);
 assert(s.pitch==0 && s.yaw==0 && norm(p.angularVelocity)==0);
 p.buttons=0x606; p.rightStick={128,128}; p.analogButtons.r2=37;
 Input::ApplyVirtualPadAim(p,s,true,false,1020251000);
 assert(p.analogButtons.r2==37); // existing analog level retained
 before=p; assert(!Input::ApplyVirtualPadAim(p,s,true,true,1020351000));
 assert(std::memcmp(&p,&before,sizeof p)==0 && !s.active);
 before=p; assert(!Input::ApplyVirtualPadAim(p,s,false,false,1020351000));
 assert(std::memcmp(&p,&before,sizeof p)==0);
 p={}; before=p; assert(!Input::ApplyVirtualPadAim(p,s,true,false,UINT64_MAX));
 assert(std::memcmp(&p,&before,sizeof p)==0);
 p.buttons=0x406; Input::ApplyVirtualPadAim(p,s,true,false,UINT64_MAX);
 Input::ApplyVirtualPadAim(p,s,true,false,1);
 assert(s.active && s.pitch==0 && s.yaw==0 && std::isfinite(p.orientation.w));
 // Forward pointing direction in world space must be independent of roll.
 // q * (0,0,1) * conjugate(q); postmultiplying roll leaves this direction alone.
 p={}; p.buttons=6; Input::VirtualPadMotionState a;
 Input::ApplyVirtualPadAim(p,a,true,false,1000);
 a.pitch=.2f; a.yaw=-.3f;
 Input::ApplyVirtualPadAim(p,a,true,false,1000);
 const auto qa=p.orientation;
 p.buttons=0x406; Input::ApplyVirtualPadAim(p,a,true,false,1000);
 const auto qb=p.orientation;
 auto forward=[](Quat q){return Vec{2*(q.x*q.z+q.w*q.y),2*(q.y*q.z-q.w*q.x),
                                  1-2*(q.x*q.x+q.y*q.y)};};
 Vec fa=forward(qa), fb=forward(qb);
 assert(std::abs(fa.x-fb.x)<1e-6f && std::abs(fa.y-fb.y)<1e-6f &&
        std::abs(fa.z-fb.z)<1e-6f);
 assert(std::abs(fa.x-std::sin(-.3f)*std::cos(.2f))<1e-6f);
 assert(std::abs(fa.y+std::sin(.2f))<1e-6f);
 // Release is a stationary sensor at the same pose, not disconnected zero gravity.
 auto retained=p.orientation; p.buttons=0; p.rightStick={255,255};
 p.analogButtons.r2=0;
 assert(Input::ApplyVirtualPadAim(p,a,true,false,101000));
 assert(std::memcmp(&p.orientation,&retained,sizeof retained)==0);
 assert(norm(p.angularVelocity)<1e-12f && std::abs(norm(p.acceleration)-1)<1e-5f);
 assert(p.buttons==0 && p.analogButtons.r2==0);
 // An unrelated key/trigger without the chord never re-centers or moves the sensor.
 p.buttons=0xA00; Input::ApplyVirtualPadAim(p,a,true,false,201000);
 assert(std::memcmp(&p.orientation,&retained,sizeof retained)==0);
 assert(p.analogButtons.r2==0 && norm(p.angularVelocity)<1e-12f);
}
''')

if __name__=='__main__': unittest.main()
