"""Execute the real preference overlays; keep PS4, title overrides and reset isolated."""
from pathlib import Path
import os
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'android-app/app/src/main/java/app/lsx4/android'
JAVA = Path(r'C:\Program Files\Android\Android Studio\jbr\bin')
SDK = Path(os.environ.get('ANDROID_HOME',
    r'C:\Users\Litesav\AppData\Local\Android\Sdk'))
ANDROID = next((SDK / f'platforms/android-{api}/android.jar' for api in (35, 36)
                if (SDK / f'platforms/android-{api}/android.jar').is_file()),
               SDK / 'platforms/android-35/android.jar')


class PlatformSettings(unittest.TestCase):
    def test_real_overlays_defaults_edit_reset_persistence_and_ps4_isolation(self):
        with tempfile.TemporaryDirectory(prefix='lsx4-platform-') as directory:
            work = Path(directory)
            for name in ('Ps5PlatformSettings', 'GameProfileSettings', 'GuestCpuBackend', 'Ps5Implementation',
                         'CpuTuningSettings'):
                (work / f'{name}.java').write_text((SOURCE / f'{name}.java').read_text())
            keys = sorted(set(re.findall(r'SettingsActivity\.(K_\w+)',
                (SOURCE/'GameProfileSettings.java').read_text()
                + (SOURCE/'Ps5PlatformSettings.java').read_text())))
            (work/'SettingsActivity.java').write_text('''package app.lsx4.android;
import android.content.*;
class SettingsActivity {static SharedPreferences prefsForGame(Context c,String t,boolean p){return null;}
''' + '\n'.join(f'static final String {key}="{key}";' for key in keys) + '}')
            (work/'Support.java').write_text('''package app.lsx4.android;
class OverlayLayoutStore {static final String PREFIX="overlay.";}
class HardwareTriggerMapper {static final String PREFIX="trigger.";}
class VulkanDriverManager {static final String SELECTION_SYSTEM="system";}
class BuildConfig {}
class SharedGameStorage {static boolean hasAccess(){return false;}
static java.io.File gamesDirectory() throws java.io.IOException{return null;}}
class R {static class string {static final int guest_cpu_backend_fex_experimental=1,
guest_cpu_backend_current=2,game_profile_unnamed_title=3;}}
''')
            (work/'Oracle.java').write_text(r'''package app.lsx4.android;
import android.content.*;import java.util.*;
public class Oracle {
 static void eq(Object a,Object b){if(!Objects.equals(a,b))throw new AssertionError(a+" != "+b);}
 static class Store implements SharedPreferences {
  Map<String,Object> data=new LinkedHashMap<>(); Set<OnSharedPreferenceChangeListener> listeners=new HashSet<>();
  public Map<String,?> getAll(){return new LinkedHashMap<>(data);}
  public String getString(String k,String d){return (String)data.getOrDefault(k,d);}
  @SuppressWarnings("unchecked") public Set<String> getStringSet(String k,Set<String>d){return (Set<String>)data.getOrDefault(k,d);}
  public int getInt(String k,int d){return (int)data.getOrDefault(k,d);}
  public long getLong(String k,long d){return (long)data.getOrDefault(k,d);}
  public float getFloat(String k,float d){return (float)data.getOrDefault(k,d);}
  public boolean getBoolean(String k,boolean d){return (boolean)data.getOrDefault(k,d);}
  public boolean contains(String k){return data.containsKey(k);}
  public void registerOnSharedPreferenceChangeListener(OnSharedPreferenceChangeListener l){listeners.add(l);}
  public void unregisterOnSharedPreferenceChangeListener(OnSharedPreferenceChangeListener l){listeners.remove(l);}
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
    if(pending.get(k)==null)data.remove(k);else data.put(k,pending.get(k));
    for(OnSharedPreferenceChangeListener l:new HashSet<>(listeners))l.onSharedPreferenceChanged(Store.this,k);
   }return true;} public void apply(){commit();}
  };}
 }
 public static void main(String[] args){
  Store base=new Store();String backend=SettingsActivity.K_GUEST_CPU_BACKEND;
  String gpu=SettingsActivity.K_ARM_GPU_FAST_PATH, res=SettingsActivity.K_RES_MODE;
  base.edit().putInt(backend,0).putInt(res,2).putBoolean(gpu,true)
    .putInt("cpu.global.preset",1).putInt("cpu.global.scheduler",1).putString("save","untouched").commit();
  Map<String,?> original=base.getAll();
  SharedPreferences ps5=Ps5PlatformSettings.wrap(base);
  eq(ps5,Ps5PlatformSettings.wrap(ps5));
  eq(Ps5PlatformSettings.isPs5Title(" ppsa28997 "),true);
  eq(Ps5PlatformSettings.isPs5Title("CUSA00556"),false);
  eq(ps5.getInt(backend,-1),1);eq(ps5.getAll().get(backend),1);eq(ps5.contains(backend),true);
  eq(base.getAll(),original); // No migration silently overwrites PS4's stored Current.
  SharedPreferences sons=GameProfileSettings.forGame(ps5,"PPSA28997");
  SharedPreferences other=GameProfileSettings.forGame(ps5,"PPSA02929");
  SharedPreferences ps4=GameProfileSettings.forGame(base,"CUSA00004");
  eq(sons.getInt(backend,-1),1);eq(other.getInt(backend,-1),1);eq(ps4.getInt(backend,-1),0);
  List<String> changes=new ArrayList<>();
  SharedPreferences.OnSharedPreferenceChangeListener listener=(p,k)->changes.add(k);
  sons.registerOnSharedPreferenceChangeListener(listener);
  ps5.edit().putInt(backend,0).putInt(res,4).putBoolean(gpu,false)
      .putInt("cpu.global.scheduler",2).commit();
  eq(changes.contains(backend),true);eq(changes.contains(res),true);
  eq(sons.getInt(backend,-1),0);eq(other.getInt(res,-1),4);
  eq(ps5.getBoolean(gpu,true),false);eq(ps5.getAll().get(res),4);
  eq(base.getInt(res,-1),2);eq(ps4.getBoolean(gpu,false),true);
  eq(CpuTuningSettings.resolvedValues(ps5,"PPSA28997").get("scheduler"),2);
  eq(CpuTuningSettings.resolvedValues(base,"CUSA00004").get("scheduler"),1);
  sons.edit().putInt(backend,1).putInt(res,5).commit();
  ps5.edit().putInt(res,6).commit();eq(sons.getInt(res,-1),5);eq(other.getInt(res,-1),6);
  eq(sons.getAll().get(res),5);eq(other.getAll().get(res),6);
  Map<String,Object> withoutPlatform=new LinkedHashMap<>();
  base.getAll().forEach((k,v)->{if(!k.startsWith(Ps5PlatformSettings.PREFIX))withoutPlatform.put(k,v);});
  Ps5PlatformSettings.reset(base);
  eq(base.getAll(),withoutPlatform);eq(ps5.getInt(backend,-1),1);eq(other.getInt(res,-1),2);
  eq(sons.getInt(res,-1),5);eq(sons.getInt(backend,-1),1);eq(base.getString("save",""),"untouched");
  eq(Ps5PlatformSettings.wrap(base).getInt(backend,-1),1);
  GameProfileSettings.clearOverrides(ps5,"PPSA28997");
  eq(sons.getInt(res,-1),2);eq(sons.getInt(backend,-1),1);
  ps5.edit().putInt(backend,0).commit();ps5.edit().clear().commit();eq(ps5.getInt(backend,-1),1);
  eq(base.getAll(),original);
  sons.unregisterOnSharedPreferenceChangeListener(listener);
  // TLOU's existing GameDB defaults and PS4 backend rule are not platform overrides.
  eq(GameProfileSettings.forGame(base,"CUSA00556").getBoolean(gpu,true),false);
  for(int e=-1;e<4;e++)for(int m=-1;m<4;m++)for(int b=-2;b<4;b++)
   eq(GuestCpuBackend.forLaunch(false,e,m,b),e==0&&m!=0?1:0);
 }
}''')
            result = subprocess.run([str(JAVA/'javac.exe'), '-cp', str(ANDROID), '-d',
                str(work), *map(str, work.glob('*.java'))], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            result = subprocess.run([str(JAVA/'java.exe'), '-cp', f'{work};{ANDROID}',
                'app.lsx4.android.Oracle'], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)

    def test_ordinary_launch_ui_and_materialized_profile_share_platform_resolution(self):
        settings=(SOURCE/'SettingsActivity.java').read_text()
        main=(SOURCE/'MainActivity.java').read_text()
        cpu=(SOURCE/'CpuTuningSettings.java').read_text()
        self.assertIn('Ps5PlatformSettings.wrap(base)',settings)
        self.assertIn('Ps5PlatformSettings.reset(basePrefs())',settings)
        self.assertIn('intent.putExtra(Ps5PlatformSettings.EXTRA_PLATFORM, "ps5")',settings)
        self.assertIn('SettingsActivity.prefsForGame(context, titleId, ps5)',cpu)
        self.assertIn('this, launchTitleId(), ps5Runtime)',main)
        self.assertIn('EXTRA_LAUNCH_GAME_PATH), ps5Runtime)',main)
        self.assertIn('getIntExtra("ps5_guest_cpu_backend", preferences.getInt(',main)

if __name__ == '__main__':
    unittest.main()
