from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/'android-app/app/src/main/java/app/lsx4/android'
JAVA=Path('C:/Program Files/Android/Android Studio/jbr/bin')


class TelemetryStorageExecution(unittest.TestCase):
    def test_real_storage_failure_does_not_start_the_sdk_or_delete_content(self):
        with tempfile.TemporaryDirectory(prefix='lsx4-telemetry-storage-') as temp:
            folder=Path(temp);package=folder/'app/lsx4/android';package.mkdir(parents=True)
            (package/'TelemetryStorage.java').write_bytes((APP/'TelemetryStorage.java').read_bytes())
            (package/'Harness.java').write_text(r'''
package app.lsx4.android;
import java.io.*;import java.nio.file.*;import java.util.*;
public class Harness {
static void check(boolean b){if(!b)throw new AssertionError();}
public static void main(String[] args)throws Exception {
 File root=new File(args[0]);check(!TelemetryStorage.prepare(null));
 File ok=new File(root,"ok");check(TelemetryStorage.prepare(ok));
 File dir=new File(ok,"datastore/firebaseSessions");check(dir.isDirectory()&&dir.list().length==0);
 File data=new File(dir,"sessionDataStore.data");Files.write(data.toPath(),new byte[]{1,2,3});
 check(TelemetryStorage.prepare(ok));check(Arrays.equals(new byte[]{1,2,3},Files.readAllBytes(data.toPath())));
 check(dir.list().length==1);
 for(String name:new String[]{"datastore","datastore/firebaseSessions"}) {
  File bad=new File(root,name.replace('/','_'));bad.mkdirs();
  File collision=new File(bad,name);collision.getParentFile().mkdirs();
  Files.write(collision.toPath(),new byte[]{42});
  check(!TelemetryStorage.prepare(bad));check(collision.isFile());
  check(Arrays.equals(new byte[]{42},Files.readAllBytes(collision.toPath())));
 }
 File notDirectory=new File(root,"notDirectory");Files.write(notDirectory.toPath(),new byte[]{7});
 check(!TelemetryStorage.prepare(notDirectory));check(Files.readAllBytes(notDirectory.toPath())[0]==7);
}
}
''')
            subprocess.run([str(JAVA/'javac.exe'),'-d',str(folder),*map(str,package.glob('*.java'))],check=True)
            subprocess.run([str(JAVA/'java.exe'),'-cp',str(folder),'app.lsx4.android.Harness',str(folder/'data')],check=True)
        text=(APP/'Telemetry.java').read_text()
        self.assertLess(text.index('TelemetryStorage.prepare(app.getFilesDir())'),text.index('FirebaseApp.initializeApp(app)'))
        self.assertIn('if(!diagnostics&&crash==null)return;',text)
        self.assertNotIn('setDefaultUncaughtExceptionHandler', (APP/'TelemetryStorage.java').read_text())


if __name__=='__main__':unittest.main()
