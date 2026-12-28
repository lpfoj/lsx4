package app.lsx4.android;

import android.util.Log;






final class UnalignedAccessGuard {
    private static boolean installed;

    private UnalignedAccessGuard() {
    }

    static synchronized void ensure() {
        if (installed) return;
        try {
            System.loadLibrary("lsx4_unaligned_guard");
            installed = install();
        } catch (UnsatisfiedLinkError error) {
            Log.w("LSX4", "unaligned access guard unavailable", error);
        }
    }

    static long emulatedAccesses() {
        try {
            return installed ? emulated() : 0;
        } catch (UnsatisfiedLinkError error) {
            return 0;
        }
    }

    private static native boolean install();

    private static native long emulated();
}
