package app.lsx4.android;

import org.junit.Test;
import static org.junit.Assert.*;

public class RibbonScrollPhysicsTest {
    @Test public void fastSwipeDoesNotSkipManyGamesOnRelease() {
        assertEquals(12f, RibbonScrollPhysics.releaseTarget(10f, 1000f), .001f);
        assertEquals(8f, RibbonScrollPhysics.releaseTarget(10f, -1000f), .001f);
        assertEquals(10f, RibbonScrollPhysics.releaseTarget(10f, 0f), .001f);
    }
    @Test public void settlingIsBoundedMonotonicAndDoesNotOvershootAtDifferentRefreshRates() {
        for (int fps : new int[]{30, 60, 90, 120}) {
            for (float target : new float[]{0f, 12f}) {
                float position = 10f;
                for (int frame = 0; frame < fps * 3; frame++) {
                    float next = RibbonScrollPhysics.step(position, target, 1f / fps);
                    assertTrue(Math.abs(next - position) <= 5f / fps + .00001f);
                    assertTrue(Math.abs(target - next) <= Math.abs(target - position));
                    position = next;
                }
                assertEquals(target, position, .01f);
            }
        }
    }
    @Test public void pauseOrDroppedFrameDoesNotReverseMotion() {
        assertEquals(3f, RibbonScrollPhysics.step(3f, 8f, 0f), 0f);
        assertEquals(3f, RibbonScrollPhysics.step(3f, 8f, -1f), 0f);
        assertTrue(RibbonScrollPhysics.step(3f, 8f, .5f) <= 5.5f);
    }
}
