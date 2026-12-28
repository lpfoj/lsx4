package app.lsx4.android;

import static org.junit.Assert.*;
import java.nio.charset.StandardCharsets;
import org.json.JSONObject;
import org.junit.Test;

public class AppAnnouncementTest {
    private JSONObject data() throws Exception {
        return new JSONObject("{\"schemaVersion\":1,\"channel\":\"gold\",\"id\":\"retro-1\",\"revision\":1,\"minVersionCode\":17,\"enabled\":true,\"localized\":{\"en\":{\"title\":\"New platforms\",\"body\":\"PS1 and PSP\"},\"ru\":{\"title\":\"Новые платформы\",\"body\":\"PS1 и PSP\"}}}");
    }
    private AppAnnouncement decode(JSONObject json) throws Exception {
        return AppAnnouncement.decode(json.toString().getBytes(StandardCharsets.UTF_8), "gold");
    }
    @Test public void channelIsExact() {
        assertEquals("gold", AppAnnouncement.channel("com.jetcalls.lsx4.gold"));
        assertEquals("free", AppAnnouncement.channel("com.jetcalls.lsx4"));
        assertNull(AppAnnouncement.channel("app.lsx4.android"));
    }
    @Test public void gateVersionAndSeen() throws Exception {
        AppAnnouncement a = decode(data());
        assertFalse(a.shouldShow(16, "")); assertTrue(a.shouldShow(17, ""));
        assertFalse(a.shouldShow(18, a.fingerprint));
        assertTrue(decode(data().put("revision", 2)).shouldShow(17, a.fingerprint));
        assertFalse(decode(data().put("enabled", false)).shouldShow(17, ""));
    }
    @Test public void changedTextNotWhitespaceTriggers() throws Exception {
        JSONObject json = data(); AppAnnouncement a = decode(json);
        assertEquals(a.fingerprint, AppAnnouncement.decode(json.toString(4).getBytes(StandardCharsets.UTF_8), "gold").fingerprint);
        json.getJSONObject("localized").getJSONObject("ru").put("body", "Изменённый текст");
        assertNotEquals(a.fingerprint, decode(json).fingerprint);
    }
    @Test public void localeFallback() throws Exception {
        AppAnnouncement a = decode(data()); assertEquals("Новые платформы", a.localized("ru-RU")[0]);
        assertEquals("New platforms", a.localized("ja-JP")[0]);
    }
    @Test(expected=IllegalArgumentException.class) public void rejectOtherChannel() throws Exception {
        AppAnnouncement.decode(data().toString().getBytes(StandardCharsets.UTF_8), "free");
    }
    @Test(expected=IllegalArgumentException.class) public void rejectMissingEnglish() throws Exception {
        JSONObject json = data(); json.getJSONObject("localized").remove("en"); decode(json);
    }
    @Test(expected=IllegalArgumentException.class) public void rejectOversize() throws Exception {
        AppAnnouncement.decode(new byte[AppAnnouncement.MAX_BYTES + 1], "gold");
    }
}
