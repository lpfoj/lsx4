package app.lsx4.android;

import android.os.Build;
import android.os.Environment;

import java.io.File;
import java.io.IOException;


final class SharedGameStorage {
    private static final String COMMON_DIRECTORY = "Emulation/PS4";

    private SharedGameStorage() {
    }

    static File gamesDirectory() throws IOException {
        if (storeDistribution()) {
            throw new IOException("Shared discovery is unavailable in this distribution");
        }
        File base = new File(Environment.getExternalStorageDirectory(), COMMON_DIRECTORY)
                .getCanonicalFile();
        return new File(base, "games").getCanonicalFile();
    }

    static boolean hasAccess() {
        if (storeDistribution()) {
            return false;
        }
        return Build.VERSION.SDK_INT < Build.VERSION_CODES.R
                || Environment.isExternalStorageManager();
    }

    private static boolean storeDistribution() {
        return "com.jetcalls.lsx4".equals(BuildConfig.APPLICATION_ID)
                || "com.jetcalls.lsx4.gold".equals(BuildConfig.APPLICATION_ID);
    }
}
