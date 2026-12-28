package app.lsx4.android;

import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;


final class AutomaticGraphicsPolicy {
    enum Tier { LOW, MEDIUM, UNCHANGED }

    static Tier tier(String gpu, long totalMemoryBytes, boolean lowRam) {
        String name = gpu == null ? "" : gpu.toLowerCase(Locale.ROOT)
                .replaceAll("[^a-z0-9]", "");
        int mali = model(name, "(?:mali|immortalis)g([0-9]+)");
        int adreno = model(name, "adreno(?:tm)?([0-9]+)");
        int xclipse = model(name, "xclipse([0-9]+)");
        boolean low = mali == 31 || mali == 51 || mali == 52 || mali == 57
                || (adreno >= 500 && adreno <= 599) || adreno == 610 || adreno == 612
                || adreno == 615 || adreno == 616 || adreno == 618 || adreno == 619;
        boolean medium = mali == 68 || mali == 76 || mali == 77 || mali == 78
                || mali == 310 || mali == 510 || mali == 610
                || (adreno >= 620 && adreno <= 659) || adreno == 710 || adreno == 720
                || adreno == 732 || adreno == 735 || xclipse == 530 || xclipse == 540 || xclipse == 550;
        if (!low && !medium) return Tier.UNCHANGED;
        if (low || lowRam || (totalMemoryBytes > 0 && totalMemoryBytes <= 4L * 1024 * 1024 * 1024))
            return Tier.LOW;
        return Tier.MEDIUM;
    }

    private static int model(String name, String pattern) {
        Matcher match = Pattern.compile(pattern).matcher(name);
        if (!match.find()) return -1;
        try { return Integer.parseInt(match.group(1)); }
        catch (NumberFormatException invalid) { return -1; }
    }

    private AutomaticGraphicsPolicy() { }
}
