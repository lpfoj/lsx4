"""Execute the production exit and lifecycle methods against a blocked native loader.

This is a JVM boundary test, not a claim of device/gameplay acceptance.
"""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def method(source, signature):
    start = source.index(signature)
    end = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]


class TerminalExit(unittest.TestCase):
    def test_production_methods_do_not_wait_for_loader_on_terminal_exit(self):
        source = (ROOT / 'android-app/app/src/main/java/app/lsx4/android/MainActivity.java').read_text(encoding='utf-8')
        bodies = '\n'.join(method(source, sig) for sig in (
            'private boolean isTerminalPs5Exit()', 'private void exitGameToLibrary()',
            'private void setRuntimePauseReason(', 'private void terminateRuntimePauseController(',
            'private void attachSurfaceIfReady()', 'private void detachSurface()'))
        code = r'''
import java.util.concurrent.*;
class MainActivity {
 static final String TAG="test"; volatile boolean gameExitRequested;
 boolean ps5Runtime,runtimeLoaded=true,runtimeHudRunning=true;
 Handler runtimeHudHandler=new Handler(); Runnable runtimeHudTick=()->{};
 Overlay dualShockOverlay=new Overlay(); PauseController runtimePauseController=new PauseController();
 Surface currentSurface=new Surface(); int handoffs;
 void handoffGameExitToLibrary(){handoffs++;}
 void resetExternalGamepadInputs(){RuntimeBridge.nativeCall();}
 void append(String s){} void setSurfaceStatus(String s){}
 String getString(int id,Object...args){return "surface";}
 BODIES
 static void require(boolean b,String m){if(!b)throw new AssertionError(m);}
 public static void main(String[]args)throws Exception{
  GameActivity game=new GameActivity();game.ps5Runtime=true;
  CountDownLatch held=new CountDownLatch(1),release=new CountDownLatch(1);
  Thread loader=new Thread(()->{synchronized(RuntimeBridge.lock){held.countDown();try{release.await();}catch(Exception e){throw new RuntimeException(e);}}});
  ExecutorService ui=Executors.newSingleThreadExecutor();loader.start();held.await();
  try{
   Future<?> exit=ui.submit(()->{
    MainActivity a=game;a.exitGameToLibrary();a.exitGameToLibrary();
    a.setRuntimePauseReason(1,true,"pause-after-exit");
    a.terminateRuntimePauseController("destroy-after-exit");
    a.detachSurface();
    // A late loader completion must not revive the retired surface.
    a.runtimeLoaded=true;a.attachSurfaceIfReady();
   });
   exit.get(1,TimeUnit.SECONDS);
   require(game.handoffs==1&&!game.runtimeHudRunning,"missing/idempotent handoff");
   require(RuntimeBridge.calls==0,"exit entered a native lock");
   // The unfixed path is genuinely blocked by the same held loader lock.
   MainActivity legacy=new MainActivity();legacy.ps5Runtime=true;
   Future<?> old=ui.submit(legacy::exitGameToLibrary);
   try{old.get(100,TimeUnit.MILLISECONDS);throw new AssertionError("control did not block");}
   catch(TimeoutException expected){}
   release.countDown();old.get(1,TimeUnit.SECONDS);
  }finally{release.countDown();loader.join();ui.shutdownNow();}
  RuntimeBridge.calls=0;
  GameActivity rotating=new GameActivity();rotating.ps5Runtime=true;
  MainActivity active=rotating;
  active.detachSurface();active.attachSurfaceIfReady();active.setRuntimePauseReason(2,true,"background");
  require(RuntimeBridge.calls==3&&active.handoffs==0,"normal rotation/background was bypassed");
  RuntimeBridge.calls=0;
  GameActivity ps4=new GameActivity();ps4.ps5Runtime=false;
  ((MainActivity)ps4).exitGameToLibrary();
  require(RuntimeBridge.calls==5&&ps4.handoffs==1,"PS4 cleanup changed");
  System.out.println("PASS blocked loader, late callbacks, ordinary rotation/background, PS4 cleanup");
 }
}
final class GameActivity extends MainActivity{}
final class RuntimeBridge{
 static final Object lock=new Object();static int calls;
 static void nativeCall(){synchronized(lock){calls++;}}
 static void stopServicePresentPump(){nativeCall();}
 static void detachPs5Surface(){nativeCall();}static void detachSurface(){nativeCall();}
 static int attachPs5Surface(Surface s){nativeCall();return 0;}
 static int attachSurface(Surface s){nativeCall();return 0;}
 static String surfaceInfo(){return "ok";}
}
final class Overlay{void resetAllInputs(){RuntimeBridge.nativeCall();}}
final class PauseController{
 void setReason(int r,boolean b){RuntimeBridge.nativeCall();}void terminate(){RuntimeBridge.nativeCall();}
 String status(){return "status";}
}
final class Handler{void removeCallbacks(Runnable r){}}
final class Surface{boolean isValid(){return true;}}
final class Telemetry{static void stage(String s){}static void error(String a,String b){}static void error(Exception e){}}
final class Log{static void w(String a,String b,Throwable t){}static void i(String a,String b){}}
final class R{static class string{static int surface_not_attached=1,surface_detached=2,surface_detach_failed=3;}}
'''.replace('BODIES', bodies)
        jdk = Path(os.environ.get('JAVA_HOME', 'C:/Program Files/Android/Android Studio/jbr')) / 'bin'
        javac = shutil.which('javac') or (str(jdk / 'javac.exe') if (jdk / 'javac.exe').is_file() else None)
        java = shutil.which('java') or (str(jdk / 'java.exe') if (jdk / 'java.exe').is_file() else None)
        self.assertIsNotNone(javac, 'JDK required for the executable regression test')
        with tempfile.TemporaryDirectory(prefix='lsx4-ps5-exit-') as raw:
            path = Path(raw) / 'MainActivity.java'
            path.write_text(code, encoding='utf-8')
            result = subprocess.run([javac, str(path)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([java, '-cp', raw, 'MainActivity'], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())
        manifest = (ROOT / 'android-app/app/src/main/AndroidManifest.xml').read_text(encoding='utf-8')
        game = manifest.split('android:name="app.lsx4.android.GameActivity"')[1].split('/>')[0]
        self.assertIn('android:process=":game"', game)
        handoff = method(source, 'private void handoffGameExitToLibrary()')
        self.assertIn('startActivity(library)', handoff)
        self.assertIn('finishAndRemoveTask()', handoff)
        self.assertIn('android.os.Process.killProcess(android.os.Process.myPid())', handoff)
        self.assertIn('PROCESS_HANDOFF_GRACE_MS', handoff)


if __name__ == '__main__':
    unittest.main()
