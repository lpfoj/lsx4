package app.lsx4.android;

final class UiCompactPolicy {
    private UiCompactPolicy() { }
    static boolean compact(int widthDp, int heightDp) {
        return heightDp > 0 && widthDp > heightDp && heightDp <= 520;
    }
    static float textSize(float originalSp, boolean compact) {
        if (!compact || originalSp <= 12) return originalSp;
        return originalSp >= 21 ? 18 : originalSp >= 16 ? 14 : 13;
    }
    static int spacing(int original, boolean compact) {
        return compact ? Math.round(original * .7f) : original;
    }
}
