package app.lsx4.android;

enum SkinSpec {
    ORIGINAL(0xffedf3fc, 0xff172439, 0xff20334d, 0xff78bcff, 16, "sans-serif"),
    CLASSIC98(0xff151515, 0xffc0c0c0, 0xffd9d9d9, 0xff000080, 0, "sans-serif"),
    TERMINAL(0xffa7f5b5, 0xff08170f, 0xff10271b, 0xff8af5a1, 0, "monospace"),
    ORBITAL(0xffe8f1f8, 0xff172734, 0xff243a49, 0xffffbb69, 4, "monospace"),
    BLUEPRINT(0xffeff7ff, 0xff123b62, 0xff1b4e78, 0xffacd9ff, 0, "monospace"),
    POCKET(0xff192b21, 0xffb8c89c, 0xffd2dfb5, 0xff264532, 0, "monospace"),
    ARCHIVE(0xff382b22, 0xfff2e6cb, 0xfffff4dc, 0xff795135, 2, "serif"),
    TOKYO(0xfff8eafa, 0xff241530, 0xff352044, 0xff65e6e9, 8, "sans-serif-condensed"),
    INK(0xff161616, 0xfffaf7ee, 0xffe9e5da, 0xff303030, 0, "sans-serif-condensed"),
    GARDEN(0xff203c30, 0xfff0f3dc, 0xffdce7c6, 0xff386246, 22, "sans-serif"),
    ANALOG(0xfff6dfb3, 0xff28282a, 0xff3c3b3a, 0xffffc57b, 5, "monospace");

    final int foreground, surface, raised, accent, radiusDp;
    final String font;

    SkinSpec(int foreground, int surface, int raised, int accent, int radiusDp, String font) {
        this.foreground = foreground;
        this.surface = surface;
        this.raised = raised;
        this.accent = accent;
        this.radiusDp = radiusDp;
        this.font = font;
    }

    static SkinSpec forTheme(int index) {
        return index >= 4 && index < 14 ? values()[index - 3] : ORIGINAL;
    }

    static int clampTheme(int index) { return index >= 0 && index < 14 ? index : 0; }


    static int availableTheme(int index) { return GoldFeatures.theme(clampTheme(index)); }

    boolean light() { return luminance(surface) > .4; }

    int muted() { return blend(foreground, surface, .25f); }

    int textColor(int original) {
        int r = original >> 16 & 255, g = original >> 8 & 255, b = original & 255;
        if (Math.max(r, Math.max(g, b)) - Math.min(r, Math.min(g, b)) <= 65
                && Math.min(r, Math.min(g, b)) > 100) {
            int rgb = Math.max(r, Math.max(g, b)) >= 225 ? foreground : muted();
            return light() ? rgb : (original & 0xff000000) | (rgb & 0xffffff);
        }
        return original;
    }

    static int blend(int first, int second, float mix) {
        int r = Math.round((first >> 16 & 255) * (1 - mix) + (second >> 16 & 255) * mix);
        int g = Math.round((first >> 8 & 255) * (1 - mix) + (second >> 8 & 255) * mix);
        int b = Math.round((first & 255) * (1 - mix) + (second & 255) * mix);
        return 0xff000000 | r << 16 | g << 8 | b;
    }

    static double luminance(int color) {
        return .2126 * channel(color >> 16 & 255) + .7152 * channel(color >> 8 & 255)
                + .0722 * channel(color & 255);
    }

    private static double channel(int value) {
        double v = value / 255.0;
        return v <= .04045 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4);
    }
}
