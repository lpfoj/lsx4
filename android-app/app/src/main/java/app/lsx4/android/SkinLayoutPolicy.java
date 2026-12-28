package app.lsx4.android;

final class SkinLayoutPolicy {
    private SkinLayoutPolicy() {}

    static int columns(int widthDp, float fontScale) {
        float scale = Math.max(1, Math.min(3, fontScale));
        return Math.max(1, Math.min(5, (int) (Math.max(1, widthDp) / (156 * scale))));
    }

    static int cardHeight(int heightDp, float fontScale) {
        return Math.max(144, Math.round((heightDp < 400 ? 144 : 184) * Math.max(1, fontScale)));
    }

    static int move(int index, int dx, int dy, int columns, int count) {
        if (count <= 0) return 0;
        int next = index + dx + dy * Math.max(1, columns);
        if (dx != 0 && index / Math.max(1, columns) != next / Math.max(1, columns)) return index;
        return next >= 0 && next < count ? next : index;
    }
}
