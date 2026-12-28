package app.lsx4.android;


final class MenuSectionLayout {
    static boolean horizontalStyle(int style) { return style == 1 || style == 3 || style == 5; }
    static int deviceRail(int width) { return Math.max(132, Math.min(220, Math.round(width * .25f))); }
    static float catalogueRailWeight(int width, boolean landscape) {
        if (!landscape) return .30f;
        return width < 720 ? .40f : .34f;
    }
    static int padding(int height) { return height < 480 ? 8 : 16; }
    static int screenshotHeight(int height) { return Math.max(80, Math.min(210, Math.round(height * .38f))); }
}
