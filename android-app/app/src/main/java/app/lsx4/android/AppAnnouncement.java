package app.lsx4.android;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Iterator;
import java.util.Locale;
import java.util.Map;
import java.util.TreeMap;
import org.json.JSONObject;


final class AppAnnouncement {
    static final int MAX_BYTES = 32768;
    final String id, channel, fingerprint;
    final int revision, minVersionCode;
    final boolean enabled;
    final Map<String, String[]> translations;

    private AppAnnouncement(String id, String channel, int revision, int minVersionCode,
            boolean enabled, Map<String, String[]> translations, String fingerprint) {
        this.id = id; this.channel = channel; this.revision = revision;
        this.minVersionCode = minVersionCode; this.enabled = enabled;
        this.translations = translations; this.fingerprint = fingerprint;
    }

    static String channel(String packageName) {
        if ("com.jetcalls.lsx4.gold".equals(packageName)) return "gold";
        if ("com.jetcalls.lsx4".equals(packageName)) return "free";
        return null;
    }

    static AppAnnouncement decode(byte[] bytes, String expectedChannel) throws Exception {
        if (bytes.length > MAX_BYTES || expectedChannel == null) throw new IllegalArgumentException("Announcement size/channel");
        JSONObject json = new JSONObject(new String(bytes, StandardCharsets.UTF_8));
        if (integer(json, "schemaVersion", 1, 1) != 1) throw new IllegalArgumentException("Schema");
        String channel = json.getString("channel");
        if (!expectedChannel.equals(channel)) throw new IllegalArgumentException("Wrong channel");
        String id = json.getString("id");
        if (!id.matches("[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}")) throw new IllegalArgumentException("ID");
        int revision = integer(json, "revision", 1, 1000000);
        int minVersion = integer(json, "minVersionCode", 1, Integer.MAX_VALUE);
        Object flag = json.get("enabled");
        if (!(flag instanceof Boolean)) throw new IllegalArgumentException("Enabled");
        JSONObject localized = json.getJSONObject("localized");
        if (localized.length() > 12) throw new IllegalArgumentException("Languages");
        TreeMap<String, String[]> translations = new TreeMap<>();
        Iterator<String> keys = localized.keys();
        while (keys.hasNext()) {
            String key = keys.next();
            if (!key.matches("[a-z]{2}(-[A-Z]{2})?")) throw new IllegalArgumentException("Language");
            JSONObject value = localized.getJSONObject(key);
            translations.put(key, new String[]{text(value, "title", 160), text(value, "body", 6000)});
        }
        if (!translations.containsKey("en")) throw new IllegalArgumentException("English fallback missing");

        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        for (String value : new String[]{channel, id, Integer.toString(revision)}) add(digest, value);
        for (Map.Entry<String, String[]> entry : translations.entrySet()) {
            add(digest, entry.getKey()); add(digest, entry.getValue()[0]); add(digest, entry.getValue()[1]);
        }
        StringBuilder hash = new StringBuilder();
        for (byte b : digest.digest()) hash.append(String.format(Locale.ROOT, "%02x", b & 255));
        return new AppAnnouncement(id, channel, revision, minVersion, (Boolean) flag, translations, hash.toString());
    }

    boolean shouldShow(int versionCode, String seenFingerprint) {
        return enabled && versionCode >= minVersionCode && !fingerprint.equals(seenFingerprint);
    }

    String[] localized(String languageTag) {
        Locale locale = Locale.forLanguageTag(languageTag == null ? "en" : languageTag);
        String key = "zh".equals(locale.getLanguage()) ? "zh-CN" : locale.getLanguage();
        return translations.getOrDefault(key, translations.get("en"));
    }

    private static void add(MessageDigest digest, String value) {
        byte[] bytes = value.getBytes(StandardCharsets.UTF_8);
        digest.update(java.nio.ByteBuffer.allocate(4).putInt(bytes.length).array()); digest.update(bytes);
    }
    private static int integer(JSONObject json, String key, int min, int max) throws Exception {
        Object value = json.get(key);
        if (!(value instanceof Integer) || (Integer) value < min || (Integer) value > max)
            throw new IllegalArgumentException(key);
        return (Integer) value;
    }
    private static String text(JSONObject json, String key, int max) throws Exception {
        String value = json.getString(key).trim();
        if (value.isEmpty() || value.length() > max) throw new IllegalArgumentException(key);
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            if (Character.isISOControl(c) && c != '\n' && c != '\t') throw new IllegalArgumentException(key);
        }
        return value;
    }
}
