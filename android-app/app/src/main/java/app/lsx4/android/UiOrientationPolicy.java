package app.lsx4.android;

final class UiOrientationPolicy {
    private UiOrientationPolicy() {}

    static boolean horizontal(int style) {
        return style == 1 || style == 3 || style == 5;
    }

    static int layoutForBounds(int style, int width, int height) {
        if (style < 1 || style > 6 || width <= 0 || height <= 0) return style;
        int first = ((style - 1) / 2) * 2 + 1;
        return width > height ? first : first + 1;
    }

    static boolean settingsRail(int widthDp, int heightDp) {
        return widthDp >= 600 && widthDp > heightDp;
    }

    static int settingsRailWidth(int widthDp) {
        return Math.max(176, Math.min(240, widthDp / 4));
    }
}
