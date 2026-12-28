"""Privacy/process/lifecycle guard; actual SDK/device receipt remains a separate gate."""
from pathlib import Path
import subprocess,tempfile
import unittest,xml.etree.ElementTree as ET
ROOT=Path(__file__).resolve().parents[1]
JAVA=ROOT/'android-app/app/src/main/java/app/lsx4/android'

class FirebaseContract(unittest.TestCase):
    def test_legacy_diagnostic_controls_are_removed_and_normal_uploads_are_disabled(self):
        ui=(JAVA/'SettingsActivity.java').read_text(encoding='utf-8')
        sharing=ui.split('private void buildDataSharing(',1)[1].split('private void buildTestModeControls(',1)[0]
        for removed in ('RemoteDiagnostics.', 'Export diagnostic ZIP', 'requestImmediateUpload', 'REQUEST_EXPORT_CRASH_REPORT'):
            self.assertNotIn(removed,sharing)
        self.assertIn('Telemetry.choose(this, checked, false)',sharing)
        self.assertIn('https://lsx4.app/privacy/',sharing)
        policy=(JAVA/'RemoteDiagnosticsPolicy.java').read_text(encoding='utf-8')
        self.assertIn('localDiagnostics && automaticUpload',policy)
        actual=(JAVA/'RemoteDiagnostics.java').read_text(encoding='utf-8')
        self.assertIn('RemoteDiagnosticsPolicy.configured(BuildConfig.LSX4_LOCAL_DIAGNOSTICS',actual)
        self.assertIn('BuildConfig.LSX4_DIAGNOSTICS_AUTO_UPLOAD',actual)

    def test_crash_reports_grouped_in_data_sharing_without_new_consent_defaults(self):
        source=(JAVA/'SettingsActivity.java').read_text(encoding='utf-8')
        self.assertIn('category(R.string.server_data_title',source)
        self.assertNotIn('root.addView(section(getString(R.string.server_data_title)))',source)
        self.assertIn('hint(getString(R.string.firebase_diagnostics_hint))',source)
        for locale in ('values','values-ru','values-de','values-es','values-fr','values-zh-rCN'):
            entries={n.get('name'):n.text for n in ET.parse(ROOT/'android-app/app/src/main/res'/locale/'firebase_strings.xml').getroot()}
            self.assertTrue(entries['server_data_title'])
            self.assertIn('Crashlytics',entries['firebase_diagnostics'])
    def test_sdk_initialization_only_behind_main_process_and_choice(self):
        text=(JAVA/'Telemetry.java').read_text()
        self.assertIn('if(!main||app==null)return;',text)
        self.assertIn('if(!diagnostics&&crash==null)return;',text)
        self.assertNotIn('FirebaseAnalytics',text)
        self.assertNotIn('logEvent(',text)
        dependencies=(ROOT/'android-app/app/build.gradle').read_text()
        self.assertNotIn('firebase-analytics',dependencies)
        self.assertNotIn('firebase-database',dependencies)
        self.assertIn('DIAGNOSTICS.equals(key)',text)
        self.assertIn('usage=false;',text)
        for path in JAVA.glob('*.java'):
            if path.name!='Telemetry.java':self.assertNotIn('FirebaseApp.initializeApp',path.read_text(encoding='utf-8'))
        self.assertNotIn('firebase-crashlytics-ndk',(ROOT/'android-app/app/build.gradle').read_text())

    def test_manifest_no_provider_auto_init_or_ad_id(self):
        tree=ET.parse(ROOT/'android-app/app/src/main/AndroidManifest.xml')
        android='{http://schemas.android.com/apk/res/android}'
        tools='{http://schemas.android.com/tools}'
        app=tree.find('application')
        provider=next(n for n in app.findall('provider') if n.get(android+'name').endswith('FirebaseInitProvider'))
        self.assertEqual('remove',provider.get(tools+'node'))
        meta={n.get(android+'name'):n.get(android+'value') for n in app.findall('meta-data')}
        for key in ('firebase_crashlytics_collection_enabled','firebase_analytics_collection_enabled',
                    'google_analytics_adid_collection_enabled','google_analytics_ssaid_collection_enabled'):
            self.assertEqual('false',meta[key])
        service=next(n for n in app.findall('service') if n.get(android+'name').endswith('TelemetryService'))
        self.assertEqual('false',service.get(android+'exported'))
        game=next(n for n in app.findall('activity') if n.get(android+'name').endswith('.GameActivity'))
        self.assertEqual(':game',game.get(android+'process'))

    def test_all_six_locales_default_on_but_explicit_opt_out_is_preserved(self):
        base=None
        for locale in ('values','values-ru','values-de','values-es','values-fr','values-zh-rCN'):
            tree=ET.parse(ROOT/'android-app/app/src/main/res'/locale/'firebase_strings.xml')
            names={node.get('name') for node in tree.findall('string')}
            if base is None:base=names
            self.assertEqual(base,names)
        text=(JAVA/'Telemetry.java').read_text()
        self.assertIn('getBoolean(DIAGNOSTICS,true)',text)
        self.assertIn('preferences(c).getBoolean(key,true)',text)
        self.assertIn('d.setChecked(enabled(activity,DIAGNOSTICS))',text)
        self.assertNotIn('putBoolean(DIAGNOSTICS,true)',text)
        self.assertNotIn('getBoolean(ANALYTICS,false)',text)
        self.assertIn('choose(activity,false,false)',text)
        self.assertNotIn('R.string.firebase_analytics',(JAVA/'SettingsActivity.java').read_text(encoding='utf-8'))

    def test_bounded_collector_and_no_renderer_polling(self):
        text=(JAVA/'NativeErrorCollector.java').read_text()
        self.assertIn('THREAD_PRIORITY_BACKGROUND',text)
        self.assertIn('--uid=',text)
        self.assertIn('line.length()<8192',text)
        self.assertNotIn('RuntimeBridge.',text)
        main=(JAVA/'MainActivity.java').read_text()
        hud=main[main.index('private final Runnable runtimeHudTick'):main.index('private final Runnable runtimeHudTick')+2500]
        self.assertNotIn('Telemetry.',hud)
        self.assertIn('Telemetry.stage("first_frame")',main)


EXIT_ACCOUNTING_HARNESS = '\npackage app.lsx4.android;\npublic final class ExpectedExitHarness {\n static DiagnosticEvent classify(int reason,int status,String stage) {\n  return DiagnosticEvent.exit(reason,status,stage);\n }\n static void check(boolean ok,String label) {if(!ok)throw new AssertionError(label);}\n public static void main(String[] args) {\n  check(classify(2,9,"exit")==null,"orderly library handoff must not be reported as a crash");\n  for(String stage:new String[]{null,"","application","game_boot","first_frame"})\n   check(classify(2,9,stage)!=null,"unmarked SIGKILL must remain visible: "+stage);\n  for(int signal:new int[]{0,7,11,15})\n   check(classify(2,signal,"exit")!=null,"other signal must remain visible: "+signal);\n  String[] categories={"os_low_memory_kill","game_java_crash","game_native_crash","game_anr"};\n  for(int i=0;i<categories.length;i++)\n   check(classify(i+3,i==2?11:0,"exit").category.equals(categories[i]),"actual failure category "+i);\n  for(int reason:new int[]{0,13})check(classify(reason,0,"exit")!=null,"unknown reason "+reason);\n  System.out.println("PASS normal retirement, unmarked kills, other signals, crashes, ANR and low memory");\n }\n}\n'

class ExpectedExitExecution(unittest.TestCase):
    def test_real_classifier_and_collector_keep_failures_but_ignore_recorded_retirement(self):
        jbr=Path('C:/Program Files/Android/Android Studio/jbr/bin')
        with tempfile.TemporaryDirectory(prefix='lsx4-expected-exit-') as temp:
            folder=Path(temp);package=folder/'app/lsx4/android';package.mkdir(parents=True)
            (package/'DiagnosticEvent.java').write_bytes((JAVA/'DiagnosticEvent.java').read_bytes())
            (package/'ExpectedExitHarness.java').write_text(EXIT_ACCOUNTING_HARNESS)
            subprocess.run([str(jbr/'javac.exe'),'-d',str(folder),*map(str,package.glob('*.java'))],check=True)
            subprocess.run([str(jbr/'java.exe'),'-cp',str(folder),'app.lsx4.android.ExpectedExitHarness'],check=True)
        collector=''.join((JAVA/'Telemetry.java').read_text().split())
        self.assertIn('DiagnosticEvent.exit(exit.getReason(),exit.getStatus(),saved.optString("stage"))',collector)

if __name__=='__main__':unittest.main()
