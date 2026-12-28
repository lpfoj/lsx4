package app.lsx4.android;

import org.junit.Test;
import static org.junit.Assert.*;

public class GoldWelcomePolicyTest {
    @Test public void existingGoldInstallWithoutNewFlagGetsWelcome() {
        assertTrue(GoldWelcomePolicy.shouldShow(true, false));
        assertFalse(GoldWelcomePolicy.shouldShow(true, true));
        assertFalse(GoldWelcomePolicy.shouldShow(false, false));
        assertFalse(GoldWelcomePolicy.shouldShow(false, true));
    }
    @Test public void systemLocaleAndEnglishFallback() {
        assertEquals("en", GoldWelcomePolicy.language((String[]) null));
        assertEquals("en", GoldWelcomePolicy.language("und", "ja-JP"));
        assertEquals("ru", GoldWelcomePolicy.language("ru-RU"));
        assertEquals("de", GoldWelcomePolicy.language("de-AT"));
        assertEquals("fr", GoldWelcomePolicy.language("ja-JP", "fr-CA"));
        assertEquals("es", GoldWelcomePolicy.language("es-AR"));
        assertEquals("zh-CN", GoldWelcomePolicy.language("zh-Hant-TW"));
        assertEquals("en", GoldWelcomePolicy.language("en-GB", "ru-RU"));
    }
    @Test public void publicNicknameIsOptionalBoundedAndPlainText() {
        assertEquals("LProj", GoldWelcomePolicy.nickname("  LProj  "));
        assertEquals("Alice", GoldWelcomePolicy.nickname("Ａlice"));
        assertFalse(GoldWelcomePolicy.validNickname(null));
        assertFalse(GoldWelcomePolicy.validNickname("  "));
        assertFalse(GoldWelcomePolicy.validNickname("<script>"));
        assertFalse(GoldWelcomePolicy.validNickname("a\nb"));
        assertFalse(GoldWelcomePolicy.validNickname("a\u202eb"));
        assertFalse(GoldWelcomePolicy.validNickname("x".repeat(41)));
        assertFalse(GoldWelcomePolicy.validNickname("\ud800"));
        assertTrue(GoldWelcomePolicy.validNickname("x".repeat(40)));
        assertTrue(GoldWelcomePolicy.validNickname("Игрок_7"));
        assertTrue(GoldWelcomePolicy.validNickname("Player 🎮"));
    }
}
