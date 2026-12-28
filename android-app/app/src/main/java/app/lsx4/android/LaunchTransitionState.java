package app.lsx4.android;

final class LaunchTransitionState {
    private final long started;
    private final double expected;
    private long ready = -1;
    private double from;
    private long tail;
    LaunchTransitionState(long started, long expectedMillis) {
        this.started = started;
        expected = Math.max(300, Math.min(180_000, expectedMillis));
    }
    double progress(long now) {
        if (ready >= 0) return from + (1 - from) * blend(now);
        double fraction = Math.max(0, now - started) / expected;
        return fraction <= 1 ? fraction * .8 : .8 + .16 * (1 - Math.exp(-(fraction - 1)));
    }
    boolean firstFrame(long now, boolean animate) {
        if (ready >= 0) return false;
        from = progress(now);
        tail = animate ? Math.max(120, Math.min(420, Math.round((1 - from) * 800))) : 0;
        ready = now;
        return true;
    }
    double blend(long now) {
        return ready < 0 ? 0 : tail == 0 ? 1 : Math.max(0, Math.min(1, (double) (now - ready) / tail));
    }
    double opacity(long now) {
        if (ready < 0) return 1;
        if (tail == 0) return 0;
        return 1 - Math.max(0, Math.min(1, (double) (now - ready - tail) / 160));
    }
    boolean ready() { return ready >= 0; }
    boolean complete(long now) { return ready >= 0 && opacity(now) == 0; }
    long loadingMillis(long now) { return Math.max(300, Math.min(180_000, (ready >= 0 ? ready : now) - started)); }
}
