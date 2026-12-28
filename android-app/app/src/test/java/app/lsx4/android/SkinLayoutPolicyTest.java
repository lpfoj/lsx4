package app.lsx4.android;

import org.junit.Test;
import static org.junit.Assert.*;

public class SkinLayoutPolicyTest {
    @Test public void portraitLandscapeTabletAndLargeFontStayWithinBounds() {
        for (int width : new int[]{240, 320, 360, 411, 640, 800, 1280}) {
            for (float font : new float[]{1, 1.3f, 1.5f, 2, 3}) {
                int columns = SkinLayoutPolicy.columns(width, font);
                assertTrue(columns >= 1 && columns <= 5);
                assertTrue(columns == 1 || width / columns >= 156 * font - 1);
                for (int height : new int[]{240, 320, 640, 900})
                    assertTrue(SkinLayoutPolicy.cardHeight(height, font) >= 144);
            }
        }
    }

    @Test public void controllerNavigationNeverWrapsRowsOrLosesFinalThemes() {
        for (int columns = 1; columns <= 5; columns++) {
            for (int index = 0; index < 14; index++) {
                for (int[] move : new int[][]{{-1, 0}, {1, 0}, {0, -1}, {0, 1}}) {
                    int target = SkinLayoutPolicy.move(index, move[0], move[1], columns, 14);
                    assertTrue(target >= 0 && target < 14);
                    if (move[0] != 0) assertEquals(index / columns, target / columns);
                }
            }
        }
        assertEquals(13, SkinLayoutPolicy.move(12, 1, 0, 2, 14));
        assertEquals(13, SkinLayoutPolicy.move(13, 0, 1, 2, 14));
    }
}
