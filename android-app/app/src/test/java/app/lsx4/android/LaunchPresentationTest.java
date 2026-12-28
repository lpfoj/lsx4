package app.lsx4.android;
import org.junit.Test;
import static org.junit.Assert.*;

public class LaunchPresentationTest {
    @Test public void timeAloneNeverRevealsGame() {
        LaunchTransitionState state = new LaunchTransitionState(100, 8000);
        for (long now : new long[]{100, 1000, 8100, 180000, 86400000}) {
            assertFalse(state.complete(now)); assertFalse(state.ready());
            assertTrue(state.progress(now) >= 0 && state.progress(now) <= .9600001);
            assertEquals(1, state.opacity(now), 0);
        }
    }
    @Test public void firstFrameIsOneShotAndTailBounded() {
        for (int wait : new int[]{0, 100, 4000, 10000, 600000}) {
            LaunchTransitionState state = new LaunchTransitionState(100, 8000); long ready = 100 + wait;
            assertTrue(state.firstFrame(ready, true)); assertFalse(state.firstFrame(ready + 99, true));
            assertTrue(state.ready()); assertFalse(state.complete(ready));
            assertTrue(state.complete(ready + 580)); assertEquals(1, state.progress(ready + 580), 0);
            assertTrue(state.loadingMillis(ready + 999) <= 180000);
        }
    }
    @Test public void reducedMotionRevealsImmediatelyButNotBeforeAFrame() {
        LaunchTransitionState state = new LaunchTransitionState(0, -10);
        assertFalse(state.complete(1)); state.firstFrame(1, false);
        assertTrue(state.complete(1)); assertEquals(0, state.opacity(1), 0);
    }
    @Test public void seededPatternsAreStableBoundedAndVaryBetweenLaunches() {
        float[] a = new float[5], b = new float[5], other = new float[5];
        for (int style = 0; style < 3; style++) {
            LaunchParticleField one = new LaunchParticleField(52, style), twin = new LaunchParticleField(52, style);
            LaunchParticleField changed = new LaunchParticleField(53, style);
            one.pose(0, 2, false, a); changed.pose(0, 2, false, other); assertFalse(java.util.Arrays.equals(a, other));
            for (int i = 0; i < LaunchParticleField.COUNT; i++) for (float seconds : new float[]{0, 3, 180, 86400}) {
                one.pose(i, seconds, false, a); twin.pose(i, seconds, false, b);
                assertArrayEquals(a, b, 0); assertTrue(a[0] >= 0 && a[0] <= 1); assertTrue(a[1] >= 0 && a[1] <= 1);
                for (float number : a) assertTrue(Float.isFinite(number));
                one.pose(i, 0, true, a); twin.pose(i, seconds, true, b); assertArrayEquals(a, b, 0);
            }
        }
    }
}
