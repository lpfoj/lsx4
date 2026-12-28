"""Execute Application startup before native constructors in every app process."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "android-app/app/src/main/java/app/lsx4/android/Lsx4Application.java"


class RuntimeUserDirectory(unittest.TestCase):
    def test_actual_application_initializes_package_specific_root_before_early_returns(self):
        java_home = Path(os.environ.get("JAVA_HOME", r"C:\Program Files\Android\Android Studio\jbr"))
        javac = shutil.which("javac") or str(java_home / "bin/javac.exe")
        java = shutil.which("java") or str(java_home / "bin/java.exe")
        self.assertTrue(Path(javac).is_file(), "JDK required for executable regression test")
        sources = {
            "app/lsx4/android/Lsx4Application.java": SOURCE.read_text(encoding="utf-8"),
            "app/lsx4/android/Telemetry.java": r'''
package app.lsx4.android;
import android.app.Application;
public class Telemetry { public static void initialize(Application app) {
 if(!android.system.Os.path.equals(new java.io.File(app.getFilesDir(),"lsx4-home/native").getAbsolutePath()))
  throw new AssertionError("Telemetry preceded native directory initialization");
} }
''',
            "app/lsx4/android/LocalCrashDiagnostics.java": r'''
package app.lsx4.android;
import android.app.Application;
public class LocalCrashDiagnostics {
 public static void initialize(Application app) {}
}
''',
            "android/app/Application.java": r'''
package android.app;
import java.io.File;
public class Application {
 public static String process="";
 public static String root="";
 public static String pkg="";
 public void onCreate() {}
 public File getFilesDir(){return new File(root);}
 public String getPackageName(){return pkg;}
 public static String getProcessName(){return process;}
}
''',
            "android/os/Build.java": r'''
package android.os;
public final class Build {
 public static class VERSION {public static int SDK_INT=36;}
 public static class VERSION_CODES {public static final int P=28;}
}
''',
            "android/system/ErrnoException.java": r'''
package android.system;
public class ErrnoException extends Exception {}
''',
            "android/system/Os.java": r'''
package android.system;
public class Os {
 public static String path="";
 public static boolean fail=false;
 public static void setenv(String key,String value,boolean overwrite)throws ErrnoException{
  if(fail)throw new ErrnoException();
  if(!key.equals("SHADPS4_USER_DIR")||!overwrite)throw new AssertionError();
  path=value;
 }
}
''',
            "app/lsx4/android/RemoteDiagnostics.java": r'''
package app.lsx4.android;
import android.app.Application;
import android.system.Os;
import java.io.File;
public class RemoteDiagnostics {
 public static int calls;
 public static void initialize(Application app){
  if(!Os.path.equals(new File(app.getFilesDir(),"lsx4-home/native").getAbsolutePath()))
   throw new AssertionError("Native constructor could still use foreign package root");
  calls++;
 }
}
''',
            "app/lsx4/android/UserDirectoryHarness.java": r'''
package app.lsx4.android;
import android.app.Application;
import android.system.Os;
import java.io.File;
public class UserDirectoryHarness {
 public static void main(String[] args){
  int cases=0;
  for(String pkg:new String[]{"com.jetcalls.lsx4","com.jetcalls.lsx4.gold","app.lsx4.android","app.lsx4.android.test"})
   for(String user:new String[]{"0","10","999"})
    for(String suffix:new String[]{"",":game",":driverprobe",":deviceinfo",":hardwareprobe"}){
     Application.pkg=pkg;Application.process=pkg+suffix;
     Application.root=new File("private app data/"+user+"/"+pkg+"/files").getAbsolutePath();
     Os.path="/data/user/0/app.lsx4.android/wrong-root";
     int before=RemoteDiagnostics.calls;
     new Lsx4Application().onCreate();
     if(!Os.path.equals(new File(Application.root,"lsx4-home/native").getAbsolutePath()))
      throw new AssertionError("Wrong native root: "+Os.path);
     boolean probe=suffix.equals(":driverprobe")||suffix.equals(":deviceinfo");
     if(RemoteDiagnostics.calls!=before+(probe?0:1))throw new AssertionError("Probe lifecycle changed");
     cases++;
    }
  Os.fail=true;int before=RemoteDiagnostics.calls;boolean refused=false;
  try{new Lsx4Application().onCreate();}catch(IllegalStateException expected){refused=true;}
  if(!refused||RemoteDiagnostics.calls!=before)throw new AssertionError("Failed environment must not fall through");
  System.out.println("PASS "+cases+" process/package/user cases; setup failure refused");
 }
}
''',
        }
        with tempfile.TemporaryDirectory(prefix="lsx4-user-directory-") as directory:
            work = Path(directory)
            for name, content in sources.items():
                path = work / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            compile_result = subprocess.run(
                [javac, "-d", str(work), *(str(work / name) for name in sources)],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(compile_result.returncode, 0, compile_result.stderr)
            result = subprocess.run(
                [java, "-cp", str(work), "app.lsx4.android.UserDirectoryHarness"],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("PASS 60", result.stdout)


if __name__ == "__main__":
    unittest.main()
