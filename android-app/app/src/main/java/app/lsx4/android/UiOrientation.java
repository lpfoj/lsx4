package app.lsx4.android;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ActivityInfo;

final class UiOrientation {
    private static final String PREFS = "lsx4_library_layout";
    private static final String STYLE = "launcher_home_style_v1";
    private static final String AUTO_ROTATE = "ui_auto_rotate_v1";
    private static final String EXTRA_AUTO = "app.lsx4.ui.auto_rotate";
    private static final String EXTRA_STYLE = "app.lsx4.ui.style";

    private UiOrientation() {}

    static boolean autoRotate(Context context) {
        Intent intent = inherited(context);
        if (intent != null && intent.hasExtra(EXTRA_AUTO)) return intent.getBooleanExtra(EXTRA_AUTO, false);
        return preferences(context).getBoolean(AUTO_ROTATE, false);
    }

    static void setAutoRotate(Context context, boolean enabled) {
        preferences(context).edit().putBoolean(AUTO_ROTATE, enabled).apply();
    }

    static int requested(Context context) {
        if (autoRotate(context)) return ActivityInfo.SCREEN_ORIENTATION_FULL_SENSOR;
        int style = style(context);
        return UiOrientationPolicy.horizontal(style)
                ? ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
                : ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT;
    }

    static int gameRequested(Context context) {
        return autoRotate(context) ? ActivityInfo.SCREEN_ORIENTATION_FULL_SENSOR
                : ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE;
    }

    static void apply(Activity activity) {
        int orientation = requested(activity);
        if (activity.getRequestedOrientation() != orientation)
            activity.setRequestedOrientation(orientation);
    }

    static void inherit(Activity activity, Intent intent) {
        intent.putExtra(EXTRA_AUTO, autoRotate(activity));
        intent.putExtra(EXTRA_STYLE, style(activity));
    }

    private static int style(Context context) {
        Intent intent = inherited(context);
        if (intent != null && intent.hasExtra(EXTRA_STYLE)) return intent.getIntExtra(EXTRA_STYLE, 2);
        return preferences(context).getInt(STYLE, 2);
    }

    private static Intent inherited(Context context) {
        if (!(context instanceof Activity)) return null;
        Activity activity = (Activity) context;

        return activity instanceof DeviceInfoActivity || activity instanceof GameActivity
                || activity instanceof OverlayEditorActivity ? activity.getIntent() : null;
    }

    private static SharedPreferences preferences(Context context) {
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }
}
