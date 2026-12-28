package app.lsx4.android;

import org.junit.Test;
import static org.junit.Assert.*;

public class UiOrientationPolicyTest {
    @Test public void allViewFamiliesKeepTheirIdentityAfterRotation() {
        for (int style = 1; style <= 6; style++) {
            int first = ((style - 1) / 2) * 2 + 1;
            assertEquals(first, UiOrientationPolicy.layoutForBounds(style, 900, 400));
            assertEquals(first + 1, UiOrientationPolicy.layoutForBounds(style, 400, 900));
            assertEquals(first, UiOrientationPolicy.layoutForBounds(
                    UiOrientationPolicy.layoutForBounds(style, 400, 900), 900, 400));
            assertEquals(style % 2 == 1, UiOrientationPolicy.horizontal(style));
        }
        assertEquals(0, UiOrientationPolicy.layoutForBounds(0, 900, 400));
        assertEquals(4, UiOrientationPolicy.layoutForBounds(4, 0, 0));
        assertFalse(UiOrientationPolicy.horizontal(-1));
        assertFalse(UiOrientationPolicy.horizontal(8));
    }

    @Test public void railOnlyUsesWideWindowsAndHasBoundedWidth() {
        assertFalse(UiOrientationPolicy.settingsRail(400, 900));
        assertFalse(UiOrientationPolicy.settingsRail(580, 320));
        assertFalse(UiOrientationPolicy.settingsRail(700, 700));
        assertTrue(UiOrientationPolicy.settingsRail(600, 320));
        assertTrue(UiOrientationPolicy.settingsRail(1100, 600));
        assertEquals(176, UiOrientationPolicy.settingsRailWidth(600));
        assertEquals(200, UiOrientationPolicy.settingsRailWidth(800));
        assertEquals(240, UiOrientationPolicy.settingsRailWidth(1600));
    }
}
