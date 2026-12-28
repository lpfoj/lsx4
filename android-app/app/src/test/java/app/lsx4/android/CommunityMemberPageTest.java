package app.lsx4.android;

import org.junit.Test;
import java.nio.charset.StandardCharsets;
import static org.junit.Assert.*;

public class CommunityMemberPageTest {
    private String user(String platform) {
        return "{\"id\":\"0123456789abcdef0123456789abcdef\",\"username\":\"Example\",\"reportCount\":2,\"supporter\":true"
                + (platform == null ? "" : ",\"clientPlatform\":\"" + platform + "\"") + "}";
    }
    private CommunityMemberPage page(String json) throws Exception { return CommunityMemberPage.decode(json.getBytes(StandardCharsets.UTF_8)); }
    private void refused(String json) {
        try { page(json); fail("Invalid page admitted"); } catch (Exception expected) { }
    }
    @Test public void registrationPlatformIsIndependentOfViewerAndOldClientsRemainReadable() throws Exception {
        for (String platform : new String[]{"android", "ios", "macos", "unknown"}) {
            CommunityMemberPage.Member member = page("{\"users\":[" + user(platform) + "],\"cursor\":null}").users.get(0);
            assertEquals(platform, member.platform); assertEquals(2, member.reports); assertTrue(member.supporter);
        }
        for (String unknown : new String[]{null, "future-platform", "Android"})
            assertEquals("unknown", page("{\"users\":[" + user(unknown) + "]}").users.get(0).platform);
    }
    @Test public void emptyAndPaginatedDirectory() throws Exception {
        assertTrue(page("{\"users\":[],\"cursor\":null}").users.isEmpty());
        assertEquals("100", page("{\"users\":[" + user("ios") + "],\"cursor\":\"100\"}").cursor);
        for (String cursor : new String[]{"0", "-1", "1&evil=1", "1000001", "01"})
            refused("{\"users\":[],\"cursor\":\"" + cursor + "\"}");
        refused("{\"users\":[],\"cursor\":100}");
    }
    @Test public void invalidIdentityDuplicatesAndTypedCountsAreRefused() {
        String member = user("android");
        refused("{\"users\":[" + member + "," + member + "]}");
        refused("{\"users\":[" + member.replace("Example", "<script>") + "]}");
        for (String count : new String[]{"-1", "1000001", "true", "1.5", "\"2\""})
            refused("{\"users\":[" + member.replace("\"reportCount\":2", "\"reportCount\":" + count) + "]}");
    }
    @Test public void payloadAndUtf8BoundsAreEnforced() throws Exception {
        try { CommunityMemberPage.decode(new byte[CommunityMemberPage.MAX_BYTES + 1]); fail(); } catch (IllegalArgumentException expected) { }
        try { CommunityMemberPage.decode(new byte[]{(byte) 0xc3, 0x28}); fail(); } catch (java.nio.charset.CharacterCodingException expected) { }
        assertFalse(page("{\"users\":[" + user("ios").replace("\"supporter\":true", "\"supporter\":false") + "]}").users.get(0).supporter);
    }
    @Test public void oneAndMultipleServerFlagsRenderIndependentlyOfRegistrationOrigin() throws Exception {
        for (String[] flags : new String[][]{{"android"},{"ios"},{"android","ios"},{}}) {
            String array = new org.json.JSONArray(java.util.Arrays.asList(flags)).toString();
            String record = user("unknown").replace("\"supporter\":true", "\"supporter\":true,\"role\":\"admin\",\"clientPlatforms\":" + array);
            CommunityMemberPage.Member member = page("{\"users\":[" + record + "]}").users.get(0);
            assertEquals(java.util.Arrays.asList(flags), member.platforms); assertTrue(member.admin);
        }
        assertEquals(java.util.Collections.singletonList("ios"), page("{\"users\":[" + user("ios") + "]}").users.get(0).platforms);
    }
}
