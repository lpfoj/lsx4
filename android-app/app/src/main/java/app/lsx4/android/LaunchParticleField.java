package app.lsx4.android;

import java.util.ArrayList;
import java.util.Random;

final class LaunchParticleField {
    static final int COUNT = 112;
    private final float[][] particles = new float[COUNT][6];
    private final float[][] maze;
    private final int style;
    LaunchParticleField(long seed, int style) {
        if (style < 0 || style > 2) throw new IllegalArgumentException("Unknown particle pattern");
        this.style = style;
        Random random = new Random(seed);
        boolean[] visited = new boolean[135];
        int[] stack = new int[135], neighbors = new int[4];
        int depth = 1; visited[0] = true;
        ArrayList<Integer> route = new ArrayList<>(); route.add(0);
        while (depth > 0) {
            int current = stack[depth - 1], x = current % 15, y = current / 15, count = 0;
            if (x > 0 && !visited[current - 1]) neighbors[count++] = current - 1;
            if (x < 14 && !visited[current + 1]) neighbors[count++] = current + 1;
            if (y > 0 && !visited[current - 15]) neighbors[count++] = current - 15;
            if (y < 8 && !visited[current + 15]) neighbors[count++] = current + 15;
            if (count == 0) { depth--; if (depth > 0) route.add(stack[depth - 1]); }
            else { int next = neighbors[random.nextInt(count)]; visited[next] = true; stack[depth++] = next; route.add(next); }
        }
        maze = new float[route.size()][2];
        for (int i = 0; i < route.size(); i++) {
            maze[i][0] = .1f + route.get(i) % 15 / 14f * .8f;
            maze[i][1] = .12f + route.get(i) / 15 / 8f * .76f;
        }
        for (float[] particle : particles) {
            particle[0] = random.nextFloat(); particle[1] = random.nextFloat();
            particle[2] = .045f + random.nextFloat() * .1f;
            particle[3] = .025f + random.nextFloat() * .08f;
            particle[4] = random.nextFloat() * 6.283185f; particle[5] = 3 + random.nextFloat() * 5.5f;
        }
    }
    void pose(int index, float seconds, boolean reduced, float[] output) {
        float[] p = particles[index];
        float time = reduced ? 0 : seconds;
        float x = wrap(p[0] + time * .016f + (float) Math.sin(time * .5f + p[4]) * p[3] * .3f);
        float y = wrap(p[1] + time * p[2]);
        float rotation = .14f * (float) Math.sin(time + p[4]), opacity = .28f + .18f * p[1];
        if (style == 1) {
            x = wrap(p[0] + (float) Math.sin(time * .65f + p[4]) * p[3] + time * .012f);
            y = wrap(p[1] + time * p[2] * .55f + (float) Math.sin(time * .4f + p[4]) * .018f);
            rotation = time * (.3f + p[2] * 4) + p[4];
        } else if (style == 2) {
            float along = wrap((float) index / COUNT + time * .018f) * (maze.length - 1);
            int a = (int) along, b = Math.min(a + 1, maze.length - 1);
            float f = along - a, phase = ((float) Math.sin(time * .45f - 1.2f) + 1) / 2;
            float blend = reduced ? 1 : phase * phase * (3 - 2 * phase);
            x += (maze[a][0] + (maze[b][0] - maze[a][0]) * f - x) * blend;
            y += (maze[a][1] + (maze[b][1] - maze[a][1]) * f - y) * blend;
            rotation = (1 - blend) * (time * .3f + p[4]); opacity = .28f + blend * .24f;
        }
        output[0] = x; output[1] = y; output[2] = rotation * 57.29578f;
        output[3] = opacity; output[4] = p[5];
    }
    private static float wrap(float value) { return value - (float) Math.floor(value); }
}
