package app.lsx4.android;

import java.nio.charset.StandardCharsets;
import org.junit.Test;
import static org.junit.Assert.*;

public class GoldOfferTest {
    private int decode(String json) throws Exception { return GoldOffer.decode(json.getBytes(StandardCharsets.UTF_8)); }
    @Test public void onlyFreeStorePackageHasPromotion() {
        assertTrue(GoldOffer.visible("com.jetcalls.lsx4"));
        for (String value : new String[]{null,"com.jetcalls.lsx4.gold","app.lsx4.android","com.jetcalls.lsx4.other"})
            assertFalse(GoldOffer.visible(value));
    }
    @Test public void countReflectsTenRealAdditionalSkins() { assertEquals(10, GoldOffer.DEFAULT_EXTRA_THEMES); }
    @Test public void publicMetadataCanUpdateCount() throws Exception {
        assertEquals(10, decode("{\"schemaVersion\":1,\"additionalThemeCount\":10}"));
        assertEquals(12, decode("{\"schemaVersion\":1,\"additionalThemeCount\":12}"));
        assertEquals(0, decode("{\"schemaVersion\":1,\"additionalThemeCount\":0}"));
    }
    @Test public void malformedUnsupportedOrUnboundedCountsAreRejected() {
        for (String json : new String[]{"{}","null","<html>",
                "{\"schemaVersion\":2,\"additionalThemeCount\":10}",
                "{\"schemaVersion\":1,\"additionalThemeCount\":-1}",
                "{\"schemaVersion\":1,\"additionalThemeCount\":101}",
                "{\"schemaVersion\":1,\"additionalThemeCount\":1.5}",
                "{\"schemaVersion\":1,\"additionalThemeCount\":\"12\"}"}) {
            try { decode(json); fail(json); } catch (Exception expected) { }
        }
    }
    @Test public void oversizedResponseIsRejected() {
        try { GoldOffer.decode(new byte[GoldOffer.MAX_BYTES+1]); fail(); } catch (Exception expected) { }
    }
    @Test public void goldLinkTargetsSeparateStorePackage() {
        assertEquals("https://play.google.com/store/apps/details?id=com.jetcalls.lsx4.gold",GoldOffer.PLAY_URL);
    }
}
