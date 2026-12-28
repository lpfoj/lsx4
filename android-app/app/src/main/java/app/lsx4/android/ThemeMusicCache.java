package app.lsx4.android;

import android.content.Context;
import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InterruptedIOException;
import java.util.function.BooleanSupplier;

final class ThemeMusicCache {
    static File prepare(Context context, int theme, BooleanSupplier current) throws IOException {
        long install;
        try { install = context.getPackageManager().getPackageInfo(context.getPackageName(), 0).lastUpdateTime; }
        catch (Exception unavailable) { throw new IOException("Missing package identity", unavailable); }
        File directory = new File(context.getCacheDir(), "menu-sounds/themes-v" + ThemeAudioProcessor.REVISION);
        if (!directory.isDirectory() && !directory.mkdirs()) throw new IOException("Cannot create theme audio cache");
        File target = new File(directory, "ambient-" + install + "-" + SkinSpec.clampTheme(theme) + ".wav");
        if (valid(target)) return target;
        File temporary = File.createTempFile("ambient-", ".tmp", directory);
        try {
            try (InputStream input = new BufferedInputStream(context.getResources().openRawResource(R.raw.menu_ambient));
                 BufferedOutputStream output = new BufferedOutputStream(new FileOutputStream(temporary))) {
                ThemeAudioProcessor.transform(input, output, theme, current);
            }
            if (!current.getAsBoolean()) throw new InterruptedIOException("Theme changed");
            if (!valid(temporary)) throw new IOException("Incomplete theme audio");
            if (!temporary.renameTo(target) && !valid(target)) throw new IOException("Cannot publish theme audio");
            return target;
        } finally { if (temporary.exists()) temporary.delete(); }
    }
    private static boolean valid(File file) {
        if (!file.isFile()) return false;
        try (InputStream input = new BufferedInputStream(new FileInputStream(file))) {
            ThemeAudioProcessor.Format format = ThemeAudioProcessor.readFormat(input);
            return file.length() == 44L + format.dataBytes;
        } catch (IOException invalid) { return false; }
    }
}
