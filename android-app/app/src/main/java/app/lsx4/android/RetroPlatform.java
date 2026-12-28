package app.lsx4.android;

import java.util.Locale;


final class RetroPlatform {
    private RetroPlatform() {}
    static boolean supported(String platform) { return "ps1".equals(platform) || "psp".equals(platform); }
    static boolean allowed(String packageName, String platform) {
        return "com.jetcalls.lsx4.gold".equals(packageName) && supported(platform);
    }
    static boolean extension(String platform, String name) {
        if (name == null) return false;
        int dot = name.lastIndexOf('.');
        String ext = dot < 0 ? "" : name.substring(dot + 1).toLowerCase(Locale.ROOT);
        if ("psp".equals(platform)) return ext.matches("iso|cso|pbp|psp|elf|prx");
        return "ps1".equals(platform) && ext.matches("cue|bin|img|iso|chd|pbp|m3u|psx");
    }
    static String badge(String platform) { return platform.toUpperCase(Locale.ROOT); }
    static String core(String platform) {
        if ("ps1".equals(platform)) return "libpcsx_rearmed_libretro_android.so";
        if ("psp".equals(platform)) return "libppsspp_libretro_android.so";
        throw new IllegalArgumentException("Unsupported retro platform");
    }
}
