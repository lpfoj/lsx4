package app.lsx4.android;
import org.junit.Test;
import java.util.Random;
import static org.junit.Assert.*;

public class GlassPixelsTest {
    @Test public void slidingBlurMatchesIndependentClampedOracle() {
        Random random = new Random(84);
        for (int w = 1; w <= 10; w++) for (int h = 1; h <= 9; h++) for (int radius = 1; radius <= 4; radius++) {
            int[] source = new int[w * h]; for (int i = 0; i < source.length; i++) source[i] = random.nextInt();
            int[] expected = oracle(oracle(source, w, h, radius, false), w, h, radius, true);
            GlassPixels.blur(source, new int[source.length], w, h, radius); assertArrayEquals(expected, source);
        }
    }
    @Test public void uniformColorsDoNotChangeAndAliasingIsRefused() {
        int[] pixels = new int[45]; java.util.Arrays.fill(pixels, 0xff127abc);
        GlassPixels.blur(pixels, new int[45], 9, 5, 16);
        for (int color : pixels) assertEquals(0xff127abc, color);
        try { GlassPixels.blur(pixels, pixels, 9, 5, 2); fail(); } catch (IllegalArgumentException expected) { }
    }
    private static int[] oracle(int[] input, int w, int h, int radius, boolean vertical) {
        int[] out = new int[input.length];
        for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) {
            int color = 0;
            for (int shift : new int[]{0, 8, 16, 24}) {
                int sum = 0;
                for (int k = -radius; k <= radius; k++) {
                    int px = vertical ? x : Math.max(0, Math.min(w - 1, x + k));
                    int py = vertical ? Math.max(0, Math.min(h - 1, y + k)) : y;
                    sum += input[py * w + px] >>> shift & 255;
                }
                color |= sum / (2 * radius + 1) << shift;
            }
            out[y * w + x] = color;
        }
        return out;
    }
}
