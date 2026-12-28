package app.lsx4.android;
import org.junit.Test;
import static org.junit.Assert.*;

public class UiListDensityTest {
    @Test public void onlyLandscapeUsesCompactRows() {
        assertTrue(UiListDensity.compact(792, 360));
        assertFalse(UiListDensity.compact(360, 792));
        assertFalse(UiListDensity.compact(360, 360));
        assertFalse(UiListDensity.compact(792, 0));
    }
    @Test public void landscapeShowsMoreRowsWithoutShrinkingHitTargetsBelow48dp() {
        assertEquals(48, UiListDensity.ribbonPitch(true));
        assertTrue(288 / UiListDensity.ribbonPitch(true) > 288 / UiListDensity.ribbonPitch(false));
        assertTrue(UiListDensity.selectedIcon(true) <= UiListDensity.ribbonPitch(true));
        assertTrue(UiListDensity.baseIcon(true) < UiListDensity.selectedIcon(true));
    }
    @Test public void portraitGeometryRemainsUnchanged() {
        assertEquals(78, UiListDensity.ribbonPitch(false));
        assertEquals(54, UiListDensity.baseIcon(false)); assertEquals(86, UiListDensity.selectedIcon(false));
        assertEquals(82, UiListDensity.classicCover(false)); assertEquals(40, UiListDensity.classicCover(true));
    }
}
