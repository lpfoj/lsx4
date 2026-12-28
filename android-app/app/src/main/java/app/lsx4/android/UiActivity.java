package app.lsx4.android;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;


public abstract class UiActivity extends Activity {
    private UiSkin.Binding skinBinding;

    @Override public void onContentChanged() {
        super.onContentChanged();
        if (skinBinding != null) skinBinding.close();
        skinBinding = UiSkin.bind(this);
    }

    @Override protected void onResume() {
        super.onResume();
        if (skinBinding != null) skinBinding.refresh();
    }

    @Override protected void onDestroy() {
        if (skinBinding != null) skinBinding.close();
        super.onDestroy();
    }

    final void previewSkin(int theme) {
        if (skinBinding != null) skinBinding.preview(theme);
    }

    @Override public void startActivityForResult(Intent intent, int requestCode, Bundle options) {
        if (intent != null && intent.getComponent() != null
                && getPackageName().equals(intent.getComponent().getPackageName())) {
            UiOrientation.inherit(this, intent);
            UiSkin.inherit(this, intent);
            GameLaunchOverlay.inherit(this, intent);
        }
        super.startActivityForResult(intent, requestCode, options);
    }
}
