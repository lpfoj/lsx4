"""PS5 explicit per-launch selection; PS4's profile-based rule stays unchanged."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]
JAVA=Path(r'C:\Program Files\Android\Android Studio\jbr\bin')

class LaunchBackend(unittest.TestCase):
    def test_real_policy_all_axes_and_invalid_values(self):
        source=(ROOT/'android-app/app/src/main/java/app/lsx4/android/GuestCpuBackend.java').read_text()
        policy=execution.block(source,'public static int forLaunch(')
        sanitize=execution.block(source,'public static int sanitize(')
        program='public class BackendOracle {static final int CURRENT=0,FEX_EXPERIMENTAL=1;'+sanitize+policy+'''
public static void main(String[]a){
 for(int execution=-1;execution<4;++execution)for(int memory=-1;memory<4;++memory)
  for(int requested=-2;requested<4;++requested){
   if(forLaunch(false,execution,memory,requested)!=(execution==0&&memory!=0?1:0))throw new AssertionError("PS4 changed");
   if(forLaunch(true,execution,memory,requested)!=(requested==1?1:0))throw new AssertionError("PS5 explicit/sanitize");
  }
}
}'''
        with tempfile.TemporaryDirectory(prefix='lsx4-ps5-backend-') as directory:
            cpp=Path(directory)/'BackendOracle.java';cpp.write_text(program)
            result=subprocess.run([str(JAVA/'javac.exe'),str(cpp)],cwd=directory,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            result=subprocess.run([str(JAVA/'java.exe'),'-cp',directory,'BackendOracle'],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_platform_default_launch_override_and_native_mismatch_gate_retained(self):
        activity=(ROOT/'android-app/app/src/main/java/app/lsx4/android/MainActivity.java').read_text()
        selector=execution.block(activity,'private void applyGuestCpuBackendSelection()')
        self.assertIn('GuestCpuBackend.forLaunch(',selector)
        self.assertIn('getIntExtra("ps5_guest_cpu_backend", preferences.getInt(',selector)
        self.assertIn('SettingsActivity.K_GUEST_CPU_BACKEND, GuestCpuBackend.FEX_EXPERIMENTAL)',selector)
        self.assertNotIn('.edit(',selector)
        self.assertIn('RuntimeBridge.setGuestCpuBackend(requestedGuestCpuBackend,',selector)
        self.assertIn('if (requestedGuestCpuBackend != effectiveGuestCpuBackend)',activity)
        routed=execution.block(activity,'void routeIntentToGameActivity(')
        self.assertIn('new Intent(source)',routed)

if __name__=='__main__':unittest.main()
