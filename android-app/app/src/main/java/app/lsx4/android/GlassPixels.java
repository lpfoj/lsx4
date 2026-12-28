package app.lsx4.android;

final class GlassPixels {
    private GlassPixels() {}
    static void blur(int[] pixels, int[] scratch, int width, int height, int radius) {
        if (width <= 0 || height <= 0 || width > Integer.MAX_VALUE / height
                || pixels.length < width * height || scratch.length < width * height || pixels == scratch
                || radius < 1 || radius > 32) throw new IllegalArgumentException("Invalid blur buffer");
        pass(pixels, scratch, width, height, radius, false);
        pass(scratch, pixels, width, height, radius, true);
    }
    private static void pass(int[] input, int[] output, int width, int height, int radius, boolean vertical) {
        int lines = vertical ? width : height, length = vertical ? height : width;
        int step = vertical ? width : 1, divisor = radius * 2 + 1;
        for (int line = 0; line < lines; line++) {
            int base = vertical ? line : line * width;
            int a = 0, r = 0, g = 0, b = 0;
            for (int k = -radius; k <= radius; k++) {
                int color = input[base + Math.max(0, Math.min(length - 1, k)) * step];
                a += color >>> 24; r += color >>> 16 & 255; g += color >>> 8 & 255; b += color & 255;
            }
            for (int position = 0; position < length; position++) {
                output[base + position * step] = a / divisor << 24 | r / divisor << 16 | g / divisor << 8 | b / divisor;
                int added = input[base + Math.min(length - 1, position + radius + 1) * step];
                int removed = input[base + Math.max(0, position - radius) * step];
                a += (added >>> 24) - (removed >>> 24);
                r += (added >>> 16 & 255) - (removed >>> 16 & 255);
                g += (added >>> 8 & 255) - (removed >>> 8 & 255);
                b += (added & 255) - (removed & 255);
            }
        }
    }
}
