package app.lsx4.android;

import org.json.JSONArray;
import org.json.JSONObject;
import java.net.URI;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

final class CommunityRecognitionFeed {
    static final int MAX_BYTES = 256_000;
    enum Kind {
        THANKS("supporters", "supporters_v1", "https://lsx45.app/api/supporters"),
        ADDITIONAL_INFORMATION("people", "credits_v1", "https://lsx45.app/api/credits");

        final String recordsKey, cacheKey, endpoint;
        Kind(String recordsKey, String cacheKey, String endpoint) {
            this.recordsKey = recordsKey; this.cacheKey = cacheKey; this.endpoint = endpoint;
        }
    }
    static final class Person {
        final String id, name, url;
        final Map<String, String> descriptions;
        Person(String id, String name, String url, Map<String, String> descriptions) {
            this.id = id; this.name = name; this.url = url;
            this.descriptions = Collections.unmodifiableMap(descriptions);
        }
        String description(String language) {
            String value = descriptions.get(language);
            if (value == null && language.startsWith("zh")) value = descriptions.get("zh-Hans");
            return value != null ? value : descriptions.getOrDefault("en", "");
        }
    }
    final List<Person> people;
    private CommunityRecognitionFeed(List<Person> people) {
        this.people = Collections.unmodifiableList(people);
    }
    static CommunityRecognitionFeed decode(byte[] bytes) throws Exception {
        return decode(bytes, Kind.THANKS);
    }
    static CommunityRecognitionFeed decode(byte[] bytes, Kind kind) throws Exception {
        if (bytes.length > MAX_BYTES) throw new IllegalArgumentException("Feed too large");
        java.nio.charset.CharsetDecoder utf8 = java.nio.charset.StandardCharsets.UTF_8.newDecoder();
        JSONObject root = new JSONObject(utf8.decode(java.nio.ByteBuffer.wrap(bytes)).toString());
        Object version = root.get("version");
        if (!(version instanceof Integer || version instanceof Long) || ((Number) version).longValue() != 1)
            throw new IllegalArgumentException("Unsupported feed version");
        JSONArray records = root.getJSONArray(kind.recordsKey);
        if (records.length() > 1000) throw new IllegalArgumentException("Too many entries");
        JSONObject supporterLinks = kind == Kind.THANKS ? root.optJSONObject("supporterLinks") : null;
        if (supporterLinks != null && supporterLinks.length() > 1000)
            throw new IllegalArgumentException("Too many supporter links");
        List<Person> people = new ArrayList<>();
        Set<String> ids = new HashSet<>();
        for (int i = 0; i < records.length(); i++) {
            if (records.get(i) instanceof String) {
                if (kind != Kind.THANKS) throw new IllegalArgumentException("Expected a public credit record");
                String name = text(records.get(i), 64, false);
                if (!ids.add(name)) throw new IllegalArgumentException("Duplicate entry");
                people.add(new Person(name, name,
                        supporterLinks == null ? null : safeLink(supporterLinks.opt(name)), new HashMap<>()));
            } else {
                JSONObject entry = records.getJSONObject(i);
                String id = text(entry.get("id"), 64, false);
                String name = text(entry.get("name"), 120, false);
                if (!ids.add(id)) throw new IllegalArgumentException("Duplicate entry");
                Map<String, String> descriptions = new HashMap<>();
                JSONObject localized = entry.optJSONObject("descriptions");
                if (localized != null) {
                    if (localized.length() > 24) throw new IllegalArgumentException("Too many translations");
                    java.util.Iterator<String> keys = localized.keys();
                    while (keys.hasNext()) {
                        String key = keys.next();
                        if (key.length() > 16) throw new IllegalArgumentException("Invalid language");
                        descriptions.put(key, text(localized.get(key), 2000, true));
                    }
                }
                people.add(new Person(id, name, safeLink(entry.opt("url")), descriptions));
            }
        }
        return new CommunityRecognitionFeed(people);
    }
    private static String text(Object value, int limit, boolean empty) {
        if (!(value instanceof String)) throw new IllegalArgumentException("Invalid text");
        String text = (String) value;
        if ((!empty && (text.isEmpty() || !text.equals(text.trim()))) || text.codePointCount(0, text.length()) > limit)
            throw new IllegalArgumentException("Invalid text length");
        for (int i = 0; i < text.length();) {
            int code = text.codePointAt(i);
            if ((Character.isISOControl(code) && !(empty && (code == '\n' || code == '\r' || code == '\t')))
                    || code >= 0xd800 && code <= 0xdfff)
                throw new IllegalArgumentException("Invalid text character");
            i += Character.charCount(code);
        }
        return text;
    }
    static String safeLink(Object value) {
        if (!(value instanceof String) || ((String) value).length() > 2048) return null;
        try {
            URI uri = new URI((String) value);
            return "https".equalsIgnoreCase(uri.getScheme()) && uri.getHost() != null
                    && uri.getRawUserInfo() == null ? uri.toASCIIString() : null;
        } catch (Exception invalid) { return null; }
    }
}
