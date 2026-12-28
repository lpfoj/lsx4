"""Run the complete production manager with controllable slow I/O boundaries.

Android services, decompression and ELF validation are test doubles. The manager's
locking, stream copy, SHA checks, private staging, publication and cleanup are real.
Archive/ELF correctness remains covered by the existing release unit tests.
"""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'android-app/app/src/main/java/app/lsx4/android'


class VulkanImportConcurrency(unittest.TestCase):
    def test_slow_import_keeps_settings_readable_and_publication_atomic(self):
        sdk = Path(os.environ.get('ANDROID_HOME', Path.home() / 'AppData/Local/Android/Sdk'))
        jars = list(sdk.glob('platforms/android-*/android.jar'))
        self.assertTrue(jars, 'Android SDK required')
        caches = [Path(os.environ.get('GRADLE_USER_HOME', ROOT.parent / '.gradle-user-home')),
                  Path.home() / '.gradle']
        json_jars = [p for c in caches for p in c.glob(
            'caches/modules-2/files-2.1/org.json/json/20240303/*/*.jar')]
        self.assertTrue(json_jars, 'Cached release org.json dependency required')
        javac = Path(shutil.which('javac') or
                     'C:/Program Files/Android/Android Studio/jbr/bin/javac.exe')
        java = javac.with_name('java.exe' if os.name == 'nt' else 'java')
        fixtures = {
            'android/os/Build.java': '''package android.os;
public class Build {public static final String FINGERPRINT="test",MODEL="test",SOC_MODEL="test";
 public static class VERSION {public static final int SDK_INT=37;}
 public static class VERSION_CODES {public static final int P=28,S=31;}}''',
            'android/content/pm/ApplicationInfo.java': '''package android.content.pm;
public class ApplicationInfo {public String nativeLibraryDir;}''',
            'android/net/Uri.java': 'package android.net; public class Uri {}',
            'android/content/ContentResolver.java': '''package android.content;
public class ContentResolver {
 public java.util.concurrent.Callable<java.io.InputStream> input;
 public java.io.InputStream openInputStream(android.net.Uri u) throws java.io.IOException {
  try {return input.call();} catch(Exception e){throw new java.io.IOException(e);}
 }}''',
            'android/content/Context.java': '''package android.content;
public class Context {
 public java.io.File root; public ContentResolver resolver=new ContentResolver();
 public java.io.File getFilesDir(){return new java.io.File(root,"files");}
 public java.io.File getCacheDir(){return new java.io.File(root,"cache");}
 public ContentResolver getContentResolver(){return resolver;}
 public android.content.pm.ApplicationInfo getApplicationInfo(){
  android.content.pm.ApplicationInfo a=new android.content.pm.ApplicationInfo();
  a.nativeLibraryDir=new java.io.File(root,"native").toString();return a;}
 public android.content.res.AssetManager getAssets(){throw new AssertionError("unused asset");}
}''',
            'app/lsx4/android/Support.java': r'''package app.lsx4.android;
import java.io.*;import java.util.*;import java.util.concurrent.*;
class AutomaticGraphicsSettings {static final String KEY="automatic";}
class BuiltInDriverCatalog {
 static class Entry {String id,payloadSha,name;}
 static List<Entry> available(android.content.Context c){return Collections.emptyList();}
}
class RuntimeBridge {
 static int extractDriverRarArchive(String a,String b,long c,int d,long e){return -1;}
 static int extractDriverSevenZipArchive(String a,String b,long c,int d,long e){return -1;}
}
class Gate {
 static volatile String phase="";static volatile boolean fail;
 static volatile CountDownLatch entered,release;
 static void arm(String p){phase=p;fail=false;entered=new CountDownLatch(1);release=new CountDownLatch(1);}
 static void pause(String p) throws IOException {
  if(!phase.equals(p))return;entered.countDown();
  try {if(!release.await(10,TimeUnit.SECONDS))throw new IOException("test gate timeout");}
  catch(InterruptedException e){Thread.currentThread().interrupt();throw new IOException(e);}
  if(fail)throw new IOException("injected I/O failure");
 }
}
class DriverArchive {
 interface NativeExtractor {void extract(File a,File b,long c,int d,long e) throws IOException;}
 static File normalize(File a,File b,long c,int d,NativeExtractor r,NativeExtractor s) throws IOException {
  Gate.pause("normalize");return a;
 }
}
class ElfVulkanDriverValidator {
 static void validate(File f) throws IOException {Gate.pause("validate");}
}
''',
            'app/lsx4/android/ImportConcurrencyCheck.java': r'''package app.lsx4.android;
import android.content.*;import android.net.Uri;import java.io.*;import java.nio.file.*;
import java.util.*;import java.util.concurrent.*;import java.util.zip.*;import java.lang.reflect.*;
public class ImportConcurrencyCheck {
 static final ExecutorService workers=Executors.newCachedThreadPool();
 static void check(boolean b,String m){if(!b)throw new AssertionError(m);}
 static byte[] archive(String name) throws Exception {
  ByteArrayOutputStream bytes=new ByteArrayOutputStream();
  try(ZipOutputStream z=new ZipOutputStream(bytes)) {
   z.putNextEntry(new ZipEntry("meta.json"));z.write("{\"libraryName\":\"libvulkan_turnip.so\"}".getBytes());z.closeEntry();
   z.putNextEntry(new ZipEntry(name));byte[] elf=new byte[4096];
   elf[0]=127;elf[1]='E';elf[2]='L';elf[3]='F';elf[4]=2;elf[5]=1;elf[16]=3;elf[18]=(byte)183;
   z.write(elf);z.closeEntry();
  }return bytes.toByteArray();
 }
 static SharedPreferences prefs() {
  Map<String,Object> values=new HashMap<>();
  values.put(VulkanDriverManager.PREF_DRIVER_SELECTION_ID,"system");
  return (SharedPreferences)Proxy.newProxyInstance(SharedPreferences.class.getClassLoader(),
   new Class[]{SharedPreferences.class},(p,m,a)->{
    if(m.getName().equals("getAll"))return values;
    if(m.getName().equals("getBoolean"))return false;
    throw new AssertionError("Unexpected preference mutation: "+m);
   });
 }
 static void readable(Context c) throws Exception {
  workers.submit(()->{
   check("system".equals(VulkanDriverManager.readSelectionId(c,prefs())),"selection changed");
   List<VulkanDriverManager.DriverEntry> list=VulkanDriverManager.listDrivers(c);
   check(list.size()==2,"unprobed/staging driver exposed");
   return null;
  }).get(1500,TimeUnit.MILLISECONDS);
 }
 static void clean(Context c) throws Exception {
  check(Objects.requireNonNull(c.getCacheDir().list()).length==0,"archive leaked");
  File slots=new File(c.getFilesDir(),"vulkan-drivers/slots");
  for(String s:Objects.requireNonNull(slots.list()))check(!s.startsWith(".importing-"),"staging leaked");
 }
 static void input(Context c,byte[] payload) {
  c.resolver.input=()->new FilterInputStream(new ByteArrayInputStream(payload)) {
   boolean first=true;
   public int read(byte[] b,int o,int n) throws IOException {
    if(first){first=false;Gate.pause("read");}return super.read(b,o,n);
   }
  };
 }
 static VulkanDriverManager.ImportResult run(Context c,String phase,boolean fail) throws Exception {
  Gate.arm(phase);input(c,archive("libvulkan_turnip.so"));
  Future<VulkanDriverManager.ImportResult> pending=workers.submit(
   ()->VulkanDriverManager.importZip(c,new Uri(),"driver.zip"));
  try {
   if(!Gate.entered.await(15,TimeUnit.SECONDS)) {
    if(pending.isDone())pending.get();
    throw new AssertionError("import did not reach "+phase);
   }
   readable(c);Gate.fail=fail;
  }finally {Gate.release.countDown();}
  try {
   VulkanDriverManager.ImportResult result=pending.get(5,TimeUnit.SECONDS);
   check(!fail,"failed import succeeded");return result;
  }catch(ExecutionException e){if(!fail)throw e;return null;}
  finally {clean(c);}
 }
 public static void main(String[] args) throws Exception {
  UUID.randomUUID(); // Warm the host entropy provider before measuring UI contention.
  Context c=new Context();c.root=new File(args[0]);c.getFilesDir().mkdirs();c.getCacheDir().mkdirs();
  File nativeDir=new File(c.root,"native");nativeDir.mkdirs();
  for(String s:new String[]{"libadrenotools.so","libhook_impl.so","libmain_hook.so"})
   Files.write(new File(nativeDir,s).toPath(),new byte[]{1});
  VulkanDriverManager.recordSystemHardwareIdentity(c,new String[]{
   "vk.vendorId","0x5143","vk.deviceId","0x12345678","vk.device","Adreno (TM) 650"});
  try {
   for(String phase:new String[]{"read","normalize","validate"}) {
    run(c,phase,true);readable(c);
    VulkanDriverManager.ImportResult first=run(c,phase,false);
    check(first.newSlot,"first import lost ownership");readable(c);
    VulkanDriverManager.ImportResult duplicate=run(c,phase,false);
    check(!duplicate.newSlot,"duplicate replaced immutable slot");
    check(first.driverPackage.sha256.equals(duplicate.driverPackage.sha256),"identity changed");
    VulkanDriverManager.discardInactiveImport(c,duplicate);
    check(first.driverPackage.library.isFile(),"duplicate removed original");
    VulkanDriverManager.discardInactiveImport(c,first);
    check(!first.driverPackage.directory.exists(),"failed-probe slot not removed");
   }
   Gate.phase="";input(c,archive("../libvulkan_turnip.so"));
   try {VulkanDriverManager.importZip(c,new Uri(),"bad.zip");throw new AssertionError("unsafe path admitted");}
   catch(IOException expected){}clean(c);
   // Two callers of the same content publish exactly one owned slot.
   input(c,archive("libvulkan_turnip.so"));
   Future<VulkanDriverManager.ImportResult> a=workers.submit(()->VulkanDriverManager.importZip(c,new Uri(),"a.zip"));
   Future<VulkanDriverManager.ImportResult> b=workers.submit(()->VulkanDriverManager.importZip(c,new Uri(),"b.zip"));
   VulkanDriverManager.ImportResult x=a.get(5,TimeUnit.SECONDS),y=b.get(5,TimeUnit.SECONDS);
   check(x.newSlot!=y.newSlot,"concurrent duplicate ownership");clean(c);readable(c);
   System.out.println("PASS: settings reads during slow copy/normalize/validate; failures, cleanup, duplicate publication");
  }finally {workers.shutdownNow();}
 }
}''',
        }
        with tempfile.TemporaryDirectory(prefix='lsx4-import-concurrency-') as directory:
            work = Path(directory)
            for name, content in fixtures.items():
                path = work / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding='utf-8')
            for name in ('VulkanDriverManager.java', 'VulkanDriverFamily.java'):
                shutil.copyfile(SOURCE / name, work / 'app/lsx4/android' / name)
            cp = os.pathsep.join(map(str, (work, json_jars[0], jars[0])))
            command = [str(javac), '-J-Xmx128m', '-encoding', 'UTF-8', '-cp', cp,
                       '-d', str(work), *map(str, work.rglob('*.java'))]
            compiled = subprocess.run(command, capture_output=True, text=True, timeout=60)
            self.assertEqual(compiled.returncode, 0, compiled.stdout + compiled.stderr)
            executed = subprocess.run([str(java), '-Xmx128m', '-cp', cp,
                'app.lsx4.android.ImportConcurrencyCheck', str(work / 'store')],
                capture_output=True, text=True, timeout=45)
            self.assertEqual(executed.returncode, 0, executed.stdout + executed.stderr)


if __name__ == '__main__':
    unittest.main()
