"""Execute the real tombstone decoder with both legal protobuf field orders."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class NativeExitTraceOrder(unittest.TestCase):
    def test_order_independent_bounded_relative_pc_decoder(self):
        code = r'''
package app.lsx4.android;
import java.io.*;import java.util.*;
class TraceHarness{
 static byte[] var(long n){ByteArrayOutputStream out=new ByteArrayOutputStream();while((n&~127L)!=0){out.write((int)n&127|128);n>>>=7;}out.write((int)n);return out.toByteArray();}
 static byte[] cat(byte[]...parts)throws Exception{ByteArrayOutputStream out=new ByteArrayOutputStream();for(byte[]p:parts)out.write(p);return out.toByteArray();}
 static byte[] num(int field,long n)throws Exception{return cat(var(field*8),var(n));}
 static byte[] msg(int field,byte[]v)throws Exception{return cat(var(field*8+2),var(v.length),v);}
 static byte[] text(int field,String v)throws Exception{return msg(field,v.getBytes("UTF-8"));}
 static byte[] thread(int tid)throws Exception{return thread(tid,"/private/app/path/liblsx4_executor_android.so");}
 static byte[] thread(int tid,String path)throws Exception{
  byte[] frame=cat(num(1,0x27820),text(6,path),text(8,"0ee5d8d921db5d7367fb805c2a2b81db0dff207d"));
  return msg(16,cat(num(1,tid),msg(2,msg(4,frame))));
 }
 static void require(boolean b,String m){if(!b)throw new AssertionError(m);}
 public static void main(String[]args)throws Exception{
  for(boolean late:new boolean[]{false,true})for(boolean unmarkable:new boolean[]{false,true}){
   byte[] bytes=late?cat(thread(5),thread(71),num(6,71)):cat(num(6,71),thread(5),thread(71));
   InputStream stream=new ByteArrayInputStream(bytes);
   if(unmarkable)stream=new FilterInputStream(stream){public boolean markSupported(){return false;}};
   List<NativeExitTrace.Frame> frames=NativeExitTrace.read(stream);
   require(frames.size()==1,"crashing thread lost when tid follows threads");
   NativeExitTrace.Frame f=frames.get(0);require(f.relativePc==0x27820,"relative PC changed");
   require(f.module.equals("liblsx4_executor_android.so")&&f.buildId.equals("0ee5d8d921db5d7367fb805c2a2b81db0dff207d"),"module/build identity lost");
   require(!f.stack().toString().contains("private"),"private path leaked");
  }
  require(NativeExitTrace.read(new ByteArrayInputStream(thread(71))).isEmpty(),"invented crashing TID");
  require(NativeExitTrace.read(new ByteArrayInputStream(cat(num(6,99),thread(71)))).isEmpty(),"wrong thread returned");
  for(String module:new String[]{"vulkan.samsung.so","vulkan.adreno.so","vulkan.mali.so","libGLES_mali.so"}){
   List<NativeExitTrace.Frame> frames=NativeExitTrace.read(new ByteArrayInputStream(cat(num(6,71),thread(71,"/private/driver/"+module+" (deleted)"))));
   require(frames.get(0).module.equals(module),"driver/deleted-module identity became unknown");
   require(!frames.get(0).stack().toString().contains("private"),"private driver path leaked");
  }
  try{NativeExitTrace.read(new ByteArrayInputStream(cat(var(130),var(9L*1024*1024))));throw new AssertionError("oversized message accepted");}catch(IOException expected){}
  System.out.println("PASS both field orders, unmarkable streams, identity/privacy, missing/wrong TID, bounded malformed input");
 }
}
'''
        jdk = Path(os.environ.get('JAVA_HOME', 'C:/Program Files/Android/Android Studio/jbr')) / 'bin'
        javac = shutil.which('javac') or str(jdk / 'javac.exe')
        java = shutil.which('java') or str(jdk / 'java.exe')
        with tempfile.TemporaryDirectory(prefix='lsx4-exit-trace-') as raw:
            package = Path(raw) / 'app/lsx4/android'
            package.mkdir(parents=True)
            production = ROOT / 'android-app/app/src/main/java/app/lsx4/android/NativeExitTrace.java'
            (package / 'NativeExitTrace.java').write_bytes(production.read_bytes())
            harness = package / 'TraceHarness.java'
            harness.write_text(code, encoding='utf-8')
            result = subprocess.run([javac, str(package / 'NativeExitTrace.java'), str(harness)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([java, '-cp', raw, 'app.lsx4.android.TraceHarness'], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())


if __name__ == '__main__':
    unittest.main()
