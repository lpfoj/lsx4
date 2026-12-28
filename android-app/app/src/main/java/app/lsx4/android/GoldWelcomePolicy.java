package app.lsx4.android;

import java.text.Normalizer;
import java.util.Locale;


final class GoldWelcomePolicy {
    static final String SEEN = "gold_welcome_v1_seen";
    static final int MAX_NICKNAME = 40;

    private GoldWelcomePolicy() {}

    static boolean shouldShow(boolean gold, boolean seen) { return gold && !seen; }

    static String language(String... tags) {
        if (tags != null) for (String tag : tags) {
            if (tag == null) continue;
            String language = Locale.forLanguageTag(tag).getLanguage();
            if ("zh".equals(language)) return "zh-CN";
            for (String supported : new String[]{"en", "es", "fr", "de", "ru"}) {
                if (supported.equals(language)) return supported;
            }
        }
        return "en";
    }

    static String nickname(String value) {
        return value == null ? "" : Normalizer.normalize(value, Normalizer.Form.NFKC).trim();
    }

    static boolean validNickname(String value) {
        String name = nickname(value);
        if (name.isEmpty() || name.codePointCount(0, name.length()) > MAX_NICKNAME) return false;
        for (int i = 0; i < name.length();) {
            int cp = name.codePointAt(i);
            if (Character.isISOControl(cp) || Character.getType(cp) == Character.FORMAT
                    || cp >= 0xd800 && cp <= 0xdfff || cp == '<' || cp == '>') return false;
            i += Character.charCount(cp);
        }
        return true;
    }
}
