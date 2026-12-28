package app.lsx4.android;

import android.content.*;


public final class TelemetryProbeReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context context,Intent intent){
        if(!BuildConfig.LSX4_LOCAL_DIAGNOSTICS||!BuildConfig.LSX4_FIREBASE_ENABLED)return;
        if(!Telemetry.enabled(context,Telemetry.DIAGNOSTICS))return;
        String mode=intent.getStringExtra("mode");
        if("java".equals(mode)||"native".equals(mode)){
            context.startActivity(new Intent(context,TelemetryCrashProbeActivity.class)
                    .putExtra("mode",mode).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        }else{
            Telemetry.state(java.util.Collections.singletonMap("diagnostic_test","true"));
            Telemetry.error("diagnostic_test","private_acceptance_probe");
        }
    }
}
