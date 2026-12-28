package app.lsx4.android;
import org.junit.Test;
import java.nio.charset.StandardCharsets;
import static org.junit.Assert.*;

public class CommunityRecognitionFeedTest {
    private CommunityRecognitionFeed decode(String text) throws Exception {
        return CommunityRecognitionFeed.decode(text.getBytes(StandardCharsets.UTF_8));
    }
    private CommunityRecognitionFeed credits(String text) throws Exception {
        return CommunityRecognitionFeed.decode(text.getBytes(StandardCharsets.UTF_8),
                CommunityRecognitionFeed.Kind.ADDITIONAL_INFORMATION);
    }
    private void refused(String text) {
        try { decode(text); fail("Accepted invalid public feed"); } catch (Exception expected) { }
    }
    @Test public void emptyIsSuccessfulNotANetworkFailure() throws Exception {
        assertTrue(decode("{\"version\":1,\"supporters\":[]}").people.isEmpty());
        refused("{\"version\":1,\"people\":[]}");
    }
    @Test public void supportersKeepUnicodeAndServerOrder() throws Exception {
        CommunityRecognitionFeed feed = decode("{\"version\":1,\"supporters\":[\"测试\",\"Anna\",\"💙\"]}");
        assertEquals("测试", feed.people.get(0).name); assertEquals("Anna", feed.people.get(1).name);
        assertNull(feed.people.get(0).url);
        refused("{\"version\":1,\"supporters\":[\"Anna\",\"Anna\"]}");
        refused("{\"version\":1,\"supporters\":[\"bad\\nname\"]}");
        refused("{\"version\":1,\"supporters\":[null]}");
        refused("{\"version\":1,\"supporters\":[\" name\"]}");
    }
    @Test public void supporterRecordsUseTranslationsAndSafeLinks() throws Exception {
        String person = "{\"id\":\"one\",\"name\":\"A < B\",\"url\":\"https://example.org/a\","
                + "\"descriptions\":{\"en\":\"English\",\"ru\":\"Описание\\nДве строки\",\"zh-Hans\":\"中文\"}}";
        CommunityRecognitionFeed.Person p = decode("{\"version\":1,\"supporters\":[" + person + "]}").people.get(0);
        assertEquals("A < B", p.name); assertEquals("English", p.description("de"));
        assertEquals("Описание\nДве строки", p.description("ru")); assertEquals("中文", p.description("zh"));
        assertEquals("https://example.org/a", p.url);
        assertNull(CommunityRecognitionFeed.safeLink("javascript:alert(1)"));
        assertNull(CommunityRecognitionFeed.safeLink("http://example.org"));
        assertNull(CommunityRecognitionFeed.safeLink("https://person:pass@example.org/"));
        refused("{\"version\":1,\"supporters\":[" + person + "," + person + "]}");
    }
    @Test public void thanksAcceptLinkedPeopleWithoutBreakingLegacyNames() throws Exception {
        String json = "{\"version\":1,\"supporters\":[\"Legacy supporter\","
                + "{\"id\":\"reddit-comprehensivebad4814\",\"name\":\"ComprehensiveBad4814\","
                + "\"url\":\"https://www.reddit.com/user/ComprehensiveBad4814/\","
                + "\"descriptions\":{\"en\":\"Testing and feedback\",\"ru\":\"Тестирование и обратная связь\"}}]}";
        CommunityRecognitionFeed feed = decode(json);
        assertEquals(2, feed.people.size());
        assertNull(feed.people.get(0).url);
        CommunityRecognitionFeed.Person p = feed.people.get(1);
        assertEquals("ComprehensiveBad4814", p.name);
        assertEquals("https://www.reddit.com/user/ComprehensiveBad4814/", p.url);
        assertEquals("Testing and feedback", p.description("de"));
        assertEquals("Тестирование и обратная связь", p.description("ru"));
        refused("{\"version\":1,\"supporters\":[{\"id\":\"a\",\"name\":\"A\"},{\"id\":\"a\",\"name\":\"B\"}]}");
        refused("{\"version\":1,\"supporters\":[{\"id\":\"x\",\"name\":42}]}");
    }
    @Test public void liveVpsSupporterLinksRemainSafe() throws Exception {
        CommunityRecognitionFeed thanks = decode("{\"version\":1,\"supporters\":[\"ComprehensiveBad4814\",\"Legacy\",\"Unsafe\"],"
                + "\"supporterLinks\":{\"ComprehensiveBad4814\":\"https://www.reddit.com/user/ComprehensiveBad4814/\","
                + "\"Unsafe\":\"javascript:alert(1)\"}}");
        assertEquals("ComprehensiveBad4814", thanks.people.get(0).name);
        assertEquals("https://www.reddit.com/user/ComprehensiveBad4814/", thanks.people.get(0).url);
        assertNull(thanks.people.get(1).url); assertNull(thanks.people.get(2).url);
    }
    @Test public void additionalInformationAcceptsSharedIosSchemaAndLocaleFallback() throws Exception {
        CommunityRecognitionFeed feed = credits("{\"version\":1,\"people\":[{\"id\":\"mr-sujano\","
                + "\"name\":\"Mr. Sujano\",\"url\":\"https://www.youtube.com/@MrSujano\"},"
                + "{\"id\":\"community\",\"name\":\"Community\",\"descriptions\":{"
                + "\"en\":\"Testing notes\",\"ru\":\"Опыт тестирования\",\"zh-Hans\":\"测试经验\"}}]}");
        assertEquals(2, feed.people.size());
        assertEquals("https://www.youtube.com/@MrSujano", feed.people.get(0).url);
        assertEquals("", feed.people.get(0).description("de"));
        assertEquals("Testing notes", feed.people.get(1).description("fr"));
        assertEquals("Опыт тестирования", feed.people.get(1).description("ru"));
        assertEquals("测试经验", feed.people.get(1).description("zh"));
        assertTrue(credits("{\"version\":1,\"people\":[]}").people.isEmpty());
    }
    @Test public void additionalInformationRejectsWrongFeedsAndUnsafeRecords() throws Exception {
        String[] invalid = {"{\"version\":1,\"supporters\":[]}", "{\"version\":2,\"people\":[]}",
                "{\"version\":1,\"people\":[\"Legacy name\"]}",
                "{\"version\":1,\"people\":[{\"id\":\"a\",\"name\":\"A\"},{\"id\":\"a\",\"name\":\"B\"}]}",
                "{\"version\":1,\"people\":[{\"id\":\"a\",\"name\":\"bad\\nname\"}]}"};
        for (String json : invalid) {
            try { credits(json); fail("Accepted invalid credit feed"); } catch (Exception expected) { }
        }
        assertNull(credits("{\"version\":1,\"people\":[{\"id\":\"a\",\"name\":\"A\","
                + "\"url\":\"javascript:alert(1)\"}]}").people.get(0).url);
    }
    @Test public void feedKindsCannotMixCachesOrEndpoints() {
        CommunityRecognitionFeed.Kind thanks = CommunityRecognitionFeed.Kind.THANKS;
        CommunityRecognitionFeed.Kind info = CommunityRecognitionFeed.Kind.ADDITIONAL_INFORMATION;
        assertEquals("supporters_v1", thanks.cacheKey);
        assertEquals("https://lsx45.app/api/supporters", thanks.endpoint);
        assertEquals("https://lsx45.app/api/credits", info.endpoint);
        assertNotEquals(thanks.cacheKey, info.cacheKey);
        assertNotEquals(thanks.recordsKey, info.recordsKey);
    }
    @Test public void versionSizeTypesAndUtf8AreBounded() throws Exception {
        refused("{\"version\":\"1\",\"supporters\":[]}");
        refused("{\"version\":2,\"supporters\":[]}");
        refused("{\"version\":1,\"supporters\":[42]}");
        StringBuilder people = new StringBuilder("{\"version\":1,\"supporters\":[");
        for (int i = 0; i < 1001; i++) { if (i > 0) people.append(','); people.append('"').append(i).append('"'); }
        refused(people.append("]}").toString());
        try { CommunityRecognitionFeed.decode(new byte[256001]); fail(); } catch (IllegalArgumentException expected) { }
        try { CommunityRecognitionFeed.decode(new byte[]{(byte) 0xc3, 0x28}); fail(); } catch (Exception expected) { }
    }
}
