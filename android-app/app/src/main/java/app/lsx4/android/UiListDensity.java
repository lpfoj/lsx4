package app.lsx4.android;

final class UiListDensity {
    private UiListDensity() { }
    static boolean compact(int width, int height) { return height > 0 && width > height; }
    static int ribbonPitch(boolean compact) { return compact ? 48 : 78; }
    static int baseIcon(boolean compact) { return compact ? 32 : 54; }
    static int selectedIcon(boolean compact) { return compact ? 40 : 86; }
    static int classicCover(boolean compact) { return compact ? 40 : 82; }
    static int horizontalCardWidth(boolean compact) { return compact ? 110 : 180; }
    static int horizontalCardHeight(boolean compact) { return compact ? 66 : 110; }
    static int libraryPitch(boolean compact) { return compact ? 112 : 150; }
    static int tilePitch(boolean compact) { return compact ? 136 : 202; }
}
