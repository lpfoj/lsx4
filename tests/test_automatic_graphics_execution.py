"""Execute production Auto/preferences/CPU resolvers with deterministic Android boundaries."""
from pathlib import Path
import os
import re
import subprocess
import tempfile
import unittest

from tests.test_vulkan_driver_import_contract import braced_block

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'android-app/app/src/main/java/app/lsx4/android'
JAVA = Path(r'C:\Program Files\Android\Android Studio\jbr\bin')
SDK = Path(os.environ.get('ANDROID_HOME',
    r'C:\Users\Litesav\AppData\Local\Android\Sdk'))
ANDROID = next((SDK / f'platforms/android-{api}/android.jar' for api in (35, 36)
                if (SDK / f'platforms/android-{api}/android.jar').is_file()),
               SDK / 'platforms/android-35/android.jar')

class AutoGraphicsExecution(unittest.TestCase):
    def test_real_resolution_preserves_manual_game_platform_and_cpu_contracts(self):
        with tempfile.TemporaryDirectory(prefix='lsx4-auto-') as directory:
            work = Path(directory)
            sources = ''
            for name in ('Ps5PlatformSettings', 'GameProfileSettings', 'GuestCpuBackend', 'Ps5Implementation',
                         'CpuTuningSettings', 'AutomaticGraphicsPolicy', 'AutomaticGraphicsSettings'):
                text = (SOURCE / f'{name}.java').read_text()
                sources += text
                (work / f'{name}.java').write_text(text)
            keys = sorted(set(re.findall(r'SettingsActivity\.(K_\w+)', sources)))
            (work/'SettingsActivity.java').write_text('''package app.lsx4.android;
import android.content.*;
class SettingsActivity {static final String PREFS="settings";
static final int RES_544P=3,RES_720P=2,RES_1080P=1;
static SharedPreferences prefsForGame(Context c,String t,boolean p){return null;}
''' + '\n'.join(f'static final String {key}="{key}";' for key in keys) + '}')
            for name, text in {
                'android/content/Context.java': '''package android.content;
public class Context {public static final int MODE_PRIVATE=0;
public static final String ACTIVITY_SERVICE="activity";
public SharedPreferences store;
public SharedPreferences getSharedPreferences(String n,int m){return store;}
public Object getSystemService(String n){return new android.app.ActivityManager();}
public String getString(int n){return "";}
public java.io.File getFilesDir(){return new java.io.File("no-device-files");}}
''',
                'android/app/ActivityManager.java': '''package android.app;
public class ActivityManager {public static class MemoryInfo {public long totalMem;}
public void getMemoryInfo(MemoryInfo m){m.totalMem=8L*1024*1024*1024;}
public boolean isLowRamDevice(){return false;}}
'''
            }.items():
                path=work/name; path.parent.mkdir(parents=True,exist_ok=True); path.write_text(text)
            driver = (SOURCE/'VulkanDriverManager.java').read_text()
            methods = '\n'.join(braced_block(driver, signature) for signature in (
                'static int readSelection(', 'static String readSelectionId(',
                'static void writeSelection(', 'static int sanitizeSelection(',
                'private static boolean persistSelection(', 'private static String sanitizeSelectionId(',
                'static String effectiveSelection('))
            (work/'Support.java').write_text('''package app.lsx4.android;
import android.content.*;import java.util.*;
class OverlayLayoutStore {static final String PREFIX="overlay.";}
class HardwareTriggerMapper {static final String PREFIX="trigger.";}
class SharedGameStorage {static boolean hasAccess(){return false;}
static java.io.File gamesDirectory() throws java.io.IOException{return null;}}
class BuildConfig {}
class R {static class string {static final int guest_cpu_backend_fex_experimental=1,
guest_cpu_backend_current=2,game_profile_unnamed_title=3;}}
class VulkanDriverManager {
static final Object IMPORT_LOCK=new Object();
static final String SELECTION_SYSTEM="system",SELECTION_AUTO="auto",SELECTION_BUNDLED="bundled",
SELECTION_IMPORTED_PREFIX="imported:",PREF_DRIVER_SELECTION="driver",PREF_DRIVER_SELECTION_ID="driver.id",LEGACY_PREF_TURNIP="legacy";
static final int DRIVER_QUALCOMM=0,DRIVER_MESA_TURNIP=1;
static String gpu="Mali-G77 MC9";
static String systemGpuName(Context c){return gpu;}
static boolean selectionIdExists(Context c,String id){return true;}
static void recoverUnavailableSelection(Context c,SharedPreferences p,String s,String r){persistSelection(p,SELECTION_SYSTEM);}
''' + methods + '}')
            (work/'Oracle.java').write_text(r'''package app.lsx4.android;
import android.content.*;import java.util.*;
public class Oracle {
 static void eq(Object a,Object b){if(!Objects.equals(a,b))throw new AssertionError(a+" != "+b);}
 static class Store implements SharedPreferences {
  Map<String,Object> data=new LinkedHashMap<>();
  public Map<String,?> getAll(){return new LinkedHashMap<>(data);}
  public String getString(String k,String d){return (String)data.getOrDefault(k,d);}
  @SuppressWarnings("unchecked") public Set<String> getStringSet(String k,Set<String>d){return (Set<String>)data.getOrDefault(k,d);}
  public int getInt(String k,int d){return (int)data.getOrDefault(k,d);}
  public long getLong(String k,long d){return (long)data.getOrDefault(k,d);}
  public float getFloat(String k,float d){return (float)data.getOrDefault(k,d);}
  public boolean getBoolean(String k,boolean d){return (boolean)data.getOrDefault(k,d);}
  public boolean contains(String k){return data.containsKey(k);}
  public void registerOnSharedPreferenceChangeListener(OnSharedPreferenceChangeListener l){}
  public void unregisterOnSharedPreferenceChangeListener(OnSharedPreferenceChangeListener l){}
  public Editor edit(){return new Editor(){Map<String,Object> pending=new HashMap<>();boolean clear;
   public Editor putString(String k,String v){pending.put(k,v);return this;}
   public Editor putStringSet(String k,Set<String>v){pending.put(k,v);return this;}
   public Editor putInt(String k,int v){pending.put(k,v);return this;}
   public Editor putLong(String k,long v){pending.put(k,v);return this;}
   public Editor putFloat(String k,float v){pending.put(k,v);return this;}
   public Editor putBoolean(String k,boolean v){pending.put(k,v);return this;}
   public Editor remove(String k){pending.put(k,null);return this;}
   public Editor clear(){clear=true;return this;}
   public boolean commit(){if(clear)data.clear();for(String k:pending.keySet()){
    if(pending.get(k)==null)data.remove(k);else data.put(k,pending.get(k));}return true;}
   public void apply(){commit();}};}
 }
 static SharedPreferences game(Context c, Store base, String id, boolean ps5){
  return AutomaticGraphicsSettings.wrap(c,GameProfileSettings.forGame(ps5?Ps5PlatformSettings.wrap(base):base,id),id,ps5);
 }
 public static void main(String[] args){
  Store base=new Store();Context c=new Context();c.store=base;
  String res=SettingsActivity.K_RES_MODE,out=SettingsActivity.K_UPSCALED_OUTPUT_RES_MODE;
  String mode=AutomaticGraphicsSettings.KEY;
  base.edit().putInt(res,1).putInt(out,0).putString("save","keep").commit();
  Map<String,?> before=base.getAll();AutomaticGraphicsSettings.initializeFreshInstall(base);eq(base.getAll(),before);
  eq(game(c,base,"CUSA07010",false).getInt(res,-1),1);
  base.edit().putBoolean(mode,true).commit();before=base.getAll();
  SharedPreferences auto=game(c,base,"CUSA07010",false);
  eq(auto.getInt(res,-1),3);eq(auto.getInt(out,-1),2);eq(auto.getAll().get(res),3);eq(base.getAll(),before);
  // All named and Custom CPU policies are exactly the old resolver output.
  for(int preset=0;preset<=4;preset++){
   CpuTuningSettings.applyPreset(base,CpuTuningSettings.GLOBAL_PREFIX,preset);
   for(String title:new String[]{"CUSA03173","CUSA00556","CUSA10349","CUSA05667","CUSA30277","CUSA53312","CUSA11628","CUSA18112","CUSA35013","CUSA00909","CUSA52139","CUSA07010","PPSA02929","PPSA28997"}){
    SharedPreferences original=GameProfileSettings.forGame(Ps5PlatformSettings.isPs5Title(title)?Ps5PlatformSettings.wrap(base):base,title);
    Map<String,Integer> expected=CpuTuningSettings.resolvedValues(original,title);
    eq(CpuTuningSettings.resolvedValues(game(c,base,title,Ps5PlatformSettings.isPs5Title(title)),title),expected);
   }
  }
  SharedPreferences manualGame=GameProfileSettings.forGame(base,"CUSA07010");
  manualGame.edit().putInt(res,4).commit();
  eq(game(c,base,"CUSA07010",false).getInt(res,-1),4);
  eq(game(c,base,"CUSA07010",false).getInt(out,-1),0); // Keep the entire explicit quality pair.
  eq(game(c,base,"CUSA09747",false).getInt(res,-1),3);
  Ps5PlatformSettings.wrap(base).edit().putInt(res,3).commit();
  eq(game(c,base,"PPSA02929",true).getInt(res,-1),3);
  eq(game(c,base,"PPSA02929",true).getInt(out,-1),0);
  eq(game(c,base,"CUSA09747",false).getInt(res,-1),3);
  for(String gpu:new String[]{"Unknown","Adreno 840","Adreno 750","Mali-G715","Mali-G77 MC9","Mali-G52 MC2"}){
   VulkanDriverManager.gpu=gpu;before=base.getAll();
   eq(game(c,base,"CUSA09747",false).getInt(res,-1),3);
   eq(game(c,base,"CUSA09747",false).getInt(out,-1),2);eq(base.getAll(),before);
  }
  VulkanDriverManager.gpu="Mali-G52 MC2";eq(game(c,base,"CUSA09747",false).getInt(res,-1),3);
  VulkanDriverManager.gpu="Mali-G77 MC9";
  // Never combine a device quality preset with an unqualified manual ICD.
  for(String driver:new String[]{"bundled","imported:"+"a".repeat(64),"bad-id"}){
   base.edit().putString("driver.id",driver).commit();before=base.getAll();
   eq(game(c,base,"CUSA09747",false).getInt(res,-1),1);
   eq(game(c,base,"CUSA09747",false).getInt(out,-1),0);eq(base.getAll(),before);
  }
  base.edit().remove("driver.id").putBoolean("legacy",true).commit();
  eq(game(c,base,"CUSA09747",false).getInt(res,-1),1);
  base.edit().remove("legacy").putInt("driver",1).commit();
  eq(game(c,base,"CUSA09747",false).getInt(res,-1),1);
  base.edit().putString("driver.id","auto").commit();
  eq(game(c,base,"CUSA09747",false).getInt(res,-1),3);
  base.edit().putString("driver.id","system").commit();
  eq(game(c,base,"CUSA09747",false).getInt(res,-1),3);
  base.edit().putBoolean(mode,false).commit();eq(game(c,base,"CUSA09747",false).getInt(res,-1),1);
  eq(base.getInt(res,-1),1);eq(base.getInt(out,-1),0);eq(base.getString("save",""),"keep");
  // Existing measured title constraints and explicit Custom fields survive.
  eq(game(c,base,"CUSA00556",false).getBoolean(SettingsActivity.K_ARM_GPU_FAST_PATH,true),false);
  Store fresh=new Store();AutomaticGraphicsSettings.initializeFreshInstall(fresh);eq(fresh.getBoolean(mode,false),true);
  eq(VulkanDriverManager.readSelectionId(c,fresh),"auto");
  eq(VulkanDriverManager.effectiveSelection(c,fresh),"system");eq(fresh.getInt("driver",-1),0);
  VulkanDriverManager.writeSelection(fresh,1);eq(VulkanDriverManager.effectiveSelection(c,fresh),"bundled");
  fresh.edit().putString("driver.id","imported:"+"a".repeat(64)).commit();before=fresh.getAll();
  eq(VulkanDriverManager.effectiveSelection(c,fresh),"imported:"+"a".repeat(64));eq(fresh.getAll(),before);
  Store legacy=new Store();legacy.edit().putInt("driver",1).commit();
  eq(VulkanDriverManager.readSelectionId(c,legacy),"bundled");
  // The whole-reference selector is a new sparse axis, never the Current/FEX id.
  Store separate=new Store();separate.edit().putInt(res,4).putString("driver.id","manual-driver")
    .putInt(SettingsActivity.K_GUEST_CPU_BACKEND,0).putString("save","keep").commit();
  before=separate.getAll();
  eq(game(c,separate,"PPSA28997",true).getInt(Ps5Implementation.KEY,0),0);
  eq(separate.getAll(),before);
  Ps5PlatformSettings.wrap(separate).edit().putInt(Ps5Implementation.KEY,1).commit();
  eq(game(c,separate,"PPSA28997",true).getInt(Ps5Implementation.KEY,0),1);
  eq(game(c,separate,"PPSA02929",true).getInt(Ps5Implementation.KEY,0),1);
  eq(game(c,separate,"CUSA00556",false).getInt(Ps5Implementation.KEY,0),0);
  game(c,separate,"PPSA28997",true).edit().putInt(Ps5Implementation.KEY,0).commit();
  eq(game(c,separate,"PPSA28997",true).getInt(Ps5Implementation.KEY,1),0);
  eq(game(c,separate,"PPSA02929",true).getInt(Ps5Implementation.KEY,0),1);
  eq(separate.getInt(res,-1),4);eq(separate.getString("driver.id",""),"manual-driver");
  eq(separate.getInt(SettingsActivity.K_GUEST_CPU_BACKEND,-1),0);eq(separate.getString("save",""),"keep");
  eq(Ps5Implementation.sanitize(-1),0);eq(Ps5Implementation.sanitize(2),0);
  eq(Ps5Implementation.sanitize(1),1);eq(Ps5Implementation.route(false,1),false);
  eq(Ps5Implementation.route(true,1),false); // Fixture explicitly disables optional runtime.
  Ps5PlatformSettings.reset(separate);
  eq(game(c,separate,"PPSA02929",true).getInt(Ps5Implementation.KEY,0),0);
  eq(game(c,separate,"PPSA28997",true).getInt(Ps5Implementation.KEY,1),0);
  eq(separate.getString("save",""),"keep");
  System.out.println("PASS: Auto overlays, 70 CPU profiles, explicit game/platform, manual restore, fresh/legacy driver selection");
 }
}''')
            result=subprocess.run([str(JAVA/'javac.exe'),'-cp',str(ANDROID),'-d',str(work),
                                   *map(str,work.rglob('*.java'))],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            result=subprocess.run([str(JAVA/'java.exe'),'-cp',f'{work};{ANDROID}',
                                   'app.lsx4.android.Oracle'],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

if __name__ == '__main__': unittest.main()
