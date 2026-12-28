package app.lsx4.android;

import org.junit.Test;
import static org.junit.Assert.*;

public final class AutomaticGraphicsPolicyTest {
    private static final long GIB = 1024L * 1024 * 1024;
    @Test public void conservativeLowBudgets() {
        for (String gpu : new String[]{"Mali-G31", "Mali-G52 MC2", "Mali-G57 MC2", "Adreno (TM) 610", "Adreno 619"})
            assertEquals(gpu, AutomaticGraphicsPolicy.Tier.LOW, AutomaticGraphicsPolicy.tier(gpu, 8 * GIB, false));
    }
    @Test public void mediumDoesNotMatchShorterModelPrefix() {
        for (String gpu : new String[]{"Mali-G77 MC9", "Mali-G310", "Mali-G610 MC6", "Adreno (TM) 650", "Samsung Xclipse 530"})
            assertEquals(gpu, AutomaticGraphicsPolicy.Tier.MEDIUM, AutomaticGraphicsPolicy.tier(gpu, 8 * GIB, false));
    }
    @Test public void memoryPressureClassIsStableNotTransientFreeRam() {
        assertEquals(AutomaticGraphicsPolicy.Tier.LOW, AutomaticGraphicsPolicy.tier("Mali-G77 MC9", 4 * GIB, false));
        assertEquals(AutomaticGraphicsPolicy.Tier.LOW, AutomaticGraphicsPolicy.tier("Adreno 650", 8 * GIB, true));
        assertEquals(AutomaticGraphicsPolicy.Tier.MEDIUM, AutomaticGraphicsPolicy.tier("Mali-G77", 0, false));
    }
    @Test public void unknownAndFastDevicesKeepExistingQuality() {
        for (String gpu : new String[]{null, "", "PowerVR Rogue", "Adreno 750", "Adreno 840", "Mali-G9999", "Mali-G715", "Mali-G777"})
            assertEquals(AutomaticGraphicsPolicy.Tier.UNCHANGED, AutomaticGraphicsPolicy.tier(gpu, 2 * GIB, true));
    }
}
