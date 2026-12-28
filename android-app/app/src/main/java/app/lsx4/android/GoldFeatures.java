package app.lsx4.android;


final class GoldFeatures {
    private GoldFeatures() {}
    static boolean available() { return "com.jetcalls.lsx4.gold".equals(BuildConfig.APPLICATION_ID); }
    static boolean purchasesAvailable() { return false; }
    static int visibleThemeCount(int catalogSize) {
        return available() ? catalogSize : Math.min(4, Math.max(0, catalogSize));
    }
    static int theme(int index) {
        return available() || index >= 0 && index < 4 ? index : 0;
    }
}
