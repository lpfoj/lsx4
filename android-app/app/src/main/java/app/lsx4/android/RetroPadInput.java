package app.lsx4.android;


final class RetroPadInput {
    private RetroPadInput() {}
    static int key(String platform, int mask) {
        switch (mask) {
            case 0x1: return 109;
            case 0x8: return 108;
            case 0x10: return 19;
            case 0x20: return 22;
            case 0x40: return 20;
            case 0x80: return 21;
            case 0x400: return 102;
            case 0x800: return 103;


            case 0x1000: return 99;
            case 0x2000: return 96;
            case 0x4000: return 97;
            case 0x8000: return 100;
            case 0x2: return "ps1".equals(platform) ? 106 : -1;
            case 0x4: return "ps1".equals(platform) ? 107 : -1;
            case 0x100: return "ps1".equals(platform) ? 104 : -1;
            case 0x200: return "ps1".equals(platform) ? 105 : -1;
            default: return -1;
        }
    }
    static float axis(int value) {
        value = Math.max(0, Math.min(255, value));
        return value < 128 ? (value - 128) / 128f : (value - 128) / 127f;
    }
    static int hardwareKey(int androidKey) {
        switch (androidKey) {
            case 96: return 97;
            case 97: return 96;
            case 99: return 100;
            case 100: return 99;
            default: return androidKey;
        }
    }
    static boolean hasAxis(String platform, int axis) { return axis >= 0 && axis < ("psp".equals(platform) ? 2 : 4); }
}
