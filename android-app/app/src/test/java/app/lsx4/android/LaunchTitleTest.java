package app.lsx4.android;
import org.junit.Test;
import static org.junit.Assert.*;

public class LaunchTitleTest {
    @Test public void actualGameNameIsRetainedAndMissingNameHasNeutralFallback() {
        assertEquals("The Last of Us Part I", LaunchTitle.clean("The Last of Us Part I", "Installed game"));
        assertEquals("Игра — Часть II", LaunchTitle.clean("  Игра\n—\tЧасть II ", "Installed game"));
        assertEquals("Installed game", LaunchTitle.clean(null, "Installed game"));
        assertEquals("Installed game", LaunchTitle.clean("\n\t", "Installed game"));
    }
    @Test public void longUnicodeNamesAreBoundedWithoutSplittingSurrogates() {
        String emoji = new String(Character.toChars(0x1f3ae));
        String longTitle = String.join("", java.util.Collections.nCopies(300, emoji));
        String title = LaunchTitle.clean(longTitle, "Installed game");
        assertEquals(257, title.codePointCount(0, title.length()));
        assertTrue(title.endsWith("…"));
        assertEquals(0x1f3ae, title.codePointAt(title.length()-3));
    }
}
