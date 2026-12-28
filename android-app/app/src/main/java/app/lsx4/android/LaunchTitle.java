package app.lsx4.android;

final class LaunchTitle {
    private LaunchTitle() {}
    static String clean(String value, String fallback) {
        if (value == null) return fallback;
        String clean = value.replaceAll("[\\p{Cntrl}\\s]+", " ").trim();
        if (clean.isEmpty()) return fallback;
        int points = clean.codePointCount(0, clean.length());
        return points > 256 ? clean.substring(0, clean.offsetByCodePoints(0, 256)) + "…" : clean;
    }
}
