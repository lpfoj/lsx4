package app.lsx4.android;

import org.junit.Test;
import static org.junit.Assert.*;

public class UiCompactPolicyTest {
    @Test public void compactGeometryIsForShortLandscapeWindowsOnly() {
        assertTrue(UiCompactPolicy.compact(792, 360));
        assertTrue(UiCompactPolicy.compact(600, 400));
        assertFalse(UiCompactPolicy.compact(360, 792));
        assertFalse(UiCompactPolicy.compact(1200, 800));
        assertFalse(UiCompactPolicy.compact(800, 0));
    }
    @Test public void typographyAndSpacingHaveReadableBoundsAndPortraitIdentity() {
        for (int original : new int[]{10, 12, 14, 16, 18, 24}) {
            assertEquals(original, UiCompactPolicy.textSize(original, false), 0);
            assertEquals(original, UiCompactPolicy.spacing(original, false));
            assertTrue(UiCompactPolicy.textSize(original, true) <= original);
            if (original >= 12) assertTrue(UiCompactPolicy.textSize(original, true) >= 12);
        }
        assertEquals(18, UiCompactPolicy.textSize(24, true), 0);
        assertEquals(14, UiCompactPolicy.spacing(20, true));
    }
    @Test public void allHorizontalFamiliesFitMoreCardsWithoutChangingPortraitMetrics() {
        assertEquals(180, UiListDensity.horizontalCardWidth(false));
        assertEquals(110, UiListDensity.horizontalCardWidth(true));
        assertTrue(UiListDensity.horizontalCardHeight(true) >= 48);
        assertTrue(720 / UiListDensity.libraryPitch(true) > 720 / UiListDensity.libraryPitch(false));
        assertTrue(720 / UiListDensity.tilePitch(true) > 720 / UiListDensity.tilePitch(false));
    }
}
