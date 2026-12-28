package app.lsx4.android;

import android.app.Activity;
import android.os.*;


public final class TelemetryCrashProbeActivity extends Activity {
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        if(!BuildConfig.LSX4_LOCAL_DIAGNOSTICS||!Telemetry.enabled(this,Telemetry.DIAGNOSTICS)){finish();return;}
        Telemetry.state(java.util.Collections.singletonMap("diagnostic_test","true"));
        Telemetry.game("CUSA00000","ps4",SettingsActivity.RES_544P,SettingsActivity.RES_720P,true);
        Telemetry.stage("runtime_init");
        new Handler(Looper.getMainLooper()).postDelayed(()->{
            if("native".equals(getIntent().getStringExtra("mode")))android.os.Process.sendSignal(android.os.Process.myPid(),11);
            else throw new IllegalStateException("PRIVATE_TEST_PATH_MUST_NOT_BE_UPLOADED");
        },2000);
    }
}
