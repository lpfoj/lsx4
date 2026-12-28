package app.lsx4.android;

public final class TileGridStateHarness {
    private static void require(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }
    private static void near(float value, float expected, String message) {
        require(Math.abs(value - expected) < 0.001f, message + ": " + value);
    }
    public static void main(String[] args) {
        TileGridState grid = new TileGridState();
        grid.setItems(101, 7, false);
        grid.setViewport(4.5f, 0.94f);
        grid.scrollBy(2.375f);
        near(grid.offset(), 5.375f, "drag retains fractional viewport instead of snapping");
        require(grid.selected() == 7, "drag changed selection");
        grid.fling(12f);
        for (int i = 0; i < 200; i++) grid.step(0.016f);
        require(grid.selected() == 7, "fling or frame processing changed selection");
        require(grid.offset() > 5.375f, "fling did not move viewport");

        float before = grid.offset();
        grid.select(21, false);
        near(grid.offset(), before, "touch selection recentered the grid");
        require(grid.selected() == 21, "touch selection failed");
        grid.select(50, true);
        near(grid.offset(), 25f + 0.94f - 4.5f, "keyboard did not minimally reveal next group");
        grid.select(1, true);
        near(grid.offset(), 0f, "keyboard did not reveal earlier group");

        grid.scrollBy(10000f);
        near(grid.offset(), 50f + 0.94f - 4.5f, "last odd item is unreachable or overscroll allowed");
        require(grid.selected() == 1, "boundary scroll changed selected tile");
        grid.fling(40f);
        grid.step(0.05f);
        near(grid.offset(), 46.44f, "outward fling crossed boundary");
        grid.scrollBy(-10000f);
        near(grid.offset(), 0f, "negative overscroll");

        grid.setItems(3, 2, false);
        grid.setViewport(8f, 0.94f);
        near(grid.offset(), 0f, "short grid should not scroll");
        grid.scrollBy(100f);
        near(grid.offset(), 0f, "short grid scrolled");
        require(grid.selected() == 2, "short grid lost selection");
        grid.setItems(0, 999, false);
        near(grid.offset(), 0f, "empty grid scroll");
        require(grid.selected() == 0, "empty selection must be safe");

        grid.setItems(100, 11, false);
        grid.setViewport(4f, 0.9f);
        grid.scrollBy(3f);
        float retained = grid.offset();
        grid.setItems(100, 11, true);
        near(grid.offset(), retained, "library refresh reset viewport");
        grid.fling(30f);
        grid.stopMotion();
        grid.step(0.04f);
        near(grid.offset(), retained, "touch down did not stop inertia");
        grid.scrollBy(Float.NaN);
        grid.fling(Float.POSITIVE_INFINITY);
        grid.step(Float.NaN);
        near(grid.offset(), retained, "invalid gesture corrupted viewport");
        System.out.println("Tile grid execution checks passed");
    }
}
