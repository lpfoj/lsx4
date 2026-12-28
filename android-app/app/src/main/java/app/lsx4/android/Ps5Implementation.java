package app.lsx4.android;


final class Ps5Implementation {
    static final String KEY = "ps5_implementation_v1";
    static final String RESOLUTION = "ps5_reference_resolution_v1";
    static final String ASYNC_SHADERS = "ps5_reference_async_shaders_v1";
    static final int LSX4 = 0;
    static final int REFERENCE = 1;

    static int sanitize(int value) { return value == REFERENCE ? REFERENCE : LSX4; }

    static boolean available() {
        return false;
    }

    static boolean route(boolean ps5, int selected) {
        return ps5 && available() && sanitize(selected) == REFERENCE;
    }

    private Ps5Implementation() {}
}
