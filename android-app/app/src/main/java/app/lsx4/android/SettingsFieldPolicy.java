package app.lsx4.android;


final class SettingsFieldPolicy {
    private SettingsFieldPolicy() { }
    static boolean inline(int widthDp) { return widthDp >= 420; }
    static boolean canPair(String left, String right, boolean leftVisible, boolean rightVisible) {
        return leftVisible && rightVisible && left != null && left.equals(right);
    }
}
