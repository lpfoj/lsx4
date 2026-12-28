package app.lsx4.android;

import org.junit.Test;
import static org.junit.Assert.*;

public class SkinSpecTest {
    @Test public void existingStoredThemeIdsKeepTheirMeaning() {
        for (int i = 0; i < 4; i++) assertEquals(SkinSpec.ORIGINAL, SkinSpec.forTheme(i));
        assertEquals(SkinSpec.CLASSIC98, SkinSpec.forTheme(4));
        assertEquals(SkinSpec.ANALOG, SkinSpec.forTheme(13));
        for (int i = 0; i < 14; i++) assertEquals(i, SkinSpec.clampTheme(i));
        for (int invalid : new int[]{-5, -1, 14, 99, Integer.MAX_VALUE}) {
            assertEquals(0, SkinSpec.clampTheme(invalid));
            assertEquals(SkinSpec.ORIGINAL, SkinSpec.forTheme(invalid));
        }
    }

    @Test public void labelsMeetNormalTextContrastInEveryPanelState() {
        for (SkinSpec skin : SkinSpec.values()) {
            for (int background : new int[]{skin.surface, skin.raised}) {
                assertTrue(skin + " foreground", contrast(skin.foreground, background) >= 4.5);
                assertTrue(skin + " secondary label", contrast(skin.muted(), background) >= 4.5);
            }
        }
    }

    @Test public void warningAndSuccessColorsAreNotFlattenedBySkinning() {
        for (SkinSpec skin : SkinSpec.values()) {
            assertEquals(0xfff04b43, skin.textColor(0xfff04b43));
            assertEquals(0xff67d391, skin.textColor(0xff67d391));
            assertEquals(skin.foreground, skin.textColor(0xffffffff));
        }
    }

    private static double contrast(int first, int second) {
        double a = SkinSpec.luminance(first), b = SkinSpec.luminance(second);
        return (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
    }
}
