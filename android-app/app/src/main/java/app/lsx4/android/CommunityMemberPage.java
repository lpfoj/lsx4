package app.lsx4.android;

import org.json.JSONArray;
import org.json.JSONObject;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.LinkedHashSet;
import java.util.Set;

final class CommunityMemberPage {
    static final int MAX_BYTES = 256_000;
    static final class Member {
        final String id, username, platform;
        final List<String> platforms;
        final int reports;
        final boolean supporter, admin;
        Member(String id, String username, String platform, List<String> platforms, int reports, boolean supporter, boolean admin) {
            this.id = id; this.username = username; this.platform = platform;
            this.platforms = Collections.unmodifiableList(platforms);
            this.reports = reports; this.supporter = supporter; this.admin = admin;
        }
    }
    final List<Member> users;
    final String cursor;
    private CommunityMemberPage(List<Member> users, String cursor) {
        this.users = Collections.unmodifiableList(users); this.cursor = cursor;
    }
    static CommunityMemberPage decode(byte[] bytes) throws Exception {
        if (bytes.length > MAX_BYTES) throw new IllegalArgumentException("Member page too large");
        JSONObject root = new JSONObject(StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(bytes)).toString());
        JSONArray entries = root.getJSONArray("users");
        if (entries.length() > 100) throw new IllegalArgumentException("Too many members in a page");
        List<Member> users = new ArrayList<>(); Set<String> ids = new HashSet<>();
        for (int index = 0; index < entries.length(); index++) {
            JSONObject entry = entries.getJSONObject(index);
            Object id = entry.get("id"), name = entry.get("username"), count = entry.get("reportCount");
            if (!(id instanceof String) || !((String) id).matches("[a-f0-9]{32}") || !ids.add((String) id)
                    || !(name instanceof String) || !((String) name).matches("[A-Za-z0-9][A-Za-z0-9_.-]{2,31}")
                    || !(count instanceof Integer || count instanceof Long)
                    || ((Number) count).longValue() < 0 || ((Number) count).longValue() > 1_000_000)
                throw new IllegalArgumentException("Invalid public member");
            Object platform = entry.opt("clientPlatform");
            String known = platform instanceof String && (platform.equals("android") || platform.equals("ios") || platform.equals("macos"))
                    ? (String) platform : "unknown";
            Set<String> flags = new LinkedHashSet<>();
            if (entry.has("clientPlatforms") && !entry.isNull("clientPlatforms")) {
                JSONArray values = entry.getJSONArray("clientPlatforms");
                if (values.length() > 3) throw new IllegalArgumentException("Too many platform flags");
                for (int flag = 0; flag < values.length(); flag++) {
                    Object value = values.get(flag);
                    if (!(value instanceof String)) throw new IllegalArgumentException("Invalid platform flag");
                    if (value.equals("android") || value.equals("ios") || value.equals("macos")) flags.add((String) value);
                }
            } else if (!known.equals("unknown")) flags.add(known);
            Object supporter = entry.get("supporter");
            if (!(supporter instanceof Boolean)) throw new IllegalArgumentException("Invalid supporter flag");
            users.add(new Member((String) id, (String) name, known, new ArrayList<>(flags), ((Number) count).intValue(),
                    (Boolean) supporter, "admin".equals(entry.opt("role"))));
        }
        String cursor = null;
        if (!root.isNull("cursor")) {
            Object value = root.get("cursor");
            if (!(value instanceof String) || !((String) value).matches("[1-9][0-9]{0,6}")
                    || Integer.parseInt((String) value) > 1_000_000)
                throw new IllegalArgumentException("Invalid member cursor");
            cursor = (String) value;
        }
        return new CommunityMemberPage(users, cursor);
    }
}
