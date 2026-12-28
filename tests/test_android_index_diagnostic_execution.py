from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class IndexDiagnostic(unittest.TestCase):
    def test_only_explicit_index_contract_failures_are_reported_without_raw_text(self):
        code = r'''
package app.lsx4.android;
class IndexDiagnosticHarness{
 static void require(boolean b,String m){if(!b)throw new AssertionError(m);}
 public static void main(String[]args){
  for(String reason:new String[]{"range","snapshot","host_span"}){
   DiagnosticEvent e=DiagnosticEvent.nativeLine("W/LSX4Native: [EXECUTOR_INDEX_BUFFER_INVALID] reason="+reason);
   require(e!=null&&e.category.equals("invalid_graphics_resource")&&e.code.equals("index_"+reason),"lost explicit contract failure");
   require(!e.report(null).toString().contains("LSX4Native"),"raw log retained");
  }
  for(String s:new String[]{"warning: GPU memory low","black frame","[EXECUTOR_INDEX_BUFFER_INVALID] reason=/private/game.bin","[EXECUTOR_INDEX_BUFFER_INVALID] reason=range private-data"})
   require(DiagnosticEvent.nativeLine(s)==null,"generic/private warning classified as a proven cause");
  require(DiagnosticEvent.nativeLine("VK_ERROR_DEVICE_LOST").category.equals("vulkan_device_lost"),"old Vulkan classification changed");
  System.out.println("PASS explicit index failure codes only; privacy and Vulkan results retained");
 }
}
'''
        jdk = Path(os.environ.get('JAVA_HOME', 'C:/Program Files/Android/Android Studio/jbr')) / 'bin'
        javac = shutil.which('javac') or str(jdk / 'javac.exe')
        java = shutil.which('java') or str(jdk / 'java.exe')
        with tempfile.TemporaryDirectory(prefix='lsx4-index-diagnostic-') as raw:
            package = Path(raw) / 'app/lsx4/android'
            package.mkdir(parents=True)
            (package / 'DiagnosticEvent.java').write_bytes((ROOT / 'android-app/app/src/main/java/app/lsx4/android/DiagnosticEvent.java').read_bytes())
            (package / 'IndexDiagnosticHarness.java').write_text(code, encoding='utf-8')
            result = subprocess.run([javac, *map(str, package.glob('*.java'))], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([java, '-cp', raw, 'app.lsx4.android.IndexDiagnosticHarness'], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())


if __name__ == '__main__':
    unittest.main()
