package app.lsx4.android;

import org.junit.Test;
import static org.junit.Assert.*;

public class MenuSectionLayoutTest {
    @Test public void allThreeHorizontalMenusKeepSectionsHorizontal() {
        for (int style : new int[]{1, 3, 5}) assertTrue(MenuSectionLayout.horizontalStyle(style));
        for (int style : new int[]{0, 2, 4, 6}) assertFalse(MenuSectionLayout.horizontalStyle(style));
    }
    @Test public void railsAndDetailsFitSmallPhonesAndTablets() {
        for (int width : new int[]{480, 600, 720, 960, 1280}) {
            assertTrue(MenuSectionLayout.deviceRail(width) >= 132);
            assertTrue(MenuSectionLayout.deviceRail(width) <= 220);
            assertTrue(width - MenuSectionLayout.deviceRail(width) - 28 >= 320);
            assertTrue(width * (1 - MenuSectionLayout.catalogueRailWeight(width, true)) > 270);
        }
        assertEquals(.30f, MenuSectionLayout.catalogueRailWeight(360, false), .001f);
    }
    @Test public void shortLandscapeDoesNotWasteHeightOnPaddingOrScreenshot() {
        assertEquals(8, MenuSectionLayout.padding(320));
        assertTrue(MenuSectionLayout.screenshotHeight(320) <= 125);
        assertEquals(210, MenuSectionLayout.screenshotHeight(800));
    }
}
