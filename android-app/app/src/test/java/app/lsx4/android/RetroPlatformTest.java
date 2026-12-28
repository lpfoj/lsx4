package app.lsx4.android;

import static org.junit.Assert.*;
import java.util.Arrays;
import org.junit.Test;

public class RetroPlatformTest {
    @Test public void exactGoldGate() {
        assertTrue(RetroPlatform.allowed("com.jetcalls.lsx4.gold", "ps1"));
        assertTrue(RetroPlatform.allowed("com.jetcalls.lsx4.gold", "psp"));
        assertFalse(RetroPlatform.allowed("com.jetcalls.lsx4", "ps1"));
        assertFalse(RetroPlatform.allowed("app.lsx4.android", "psp"));
        assertFalse(RetroPlatform.allowed("com.jetcalls.lsx4.gold", "ps5"));
    }
    @Test public void formatsAndBadges() {
        assertTrue(RetroPlatform.extension("ps1", "Game.CHD")); assertTrue(RetroPlatform.extension("ps1", "Game.cue"));
        assertFalse(RetroPlatform.extension("ps1", "Game.cso")); assertTrue(RetroPlatform.extension("psp", "Game.psp"));
        assertFalse(RetroPlatform.extension("psp", "Game.pkg")); assertEquals("PS1", RetroPlatform.badge("ps1"));
        assertEquals("PSP", RetroPlatform.badge("psp"));
    }
    @Test public void cueSelectsTracksAsDependencies() throws Exception {
        assertEquals("Game.cue", RetroLibrary.selectMain("ps1", Arrays.asList("Game (Track 1).bin", "Game (Track 2).bin", "Game.cue")));
        assertEquals("Game.m3u", RetroLibrary.selectMain("ps1", Arrays.asList("Disc1.cue", "Disc2.cue", "Game.m3u")));
    }
    @Test(expected=java.io.IOException.class) public void multipleGamesRejected() throws Exception {
        RetroLibrary.selectMain("psp", Arrays.asList("Game1.iso", "Game2.iso"));
    }
}
