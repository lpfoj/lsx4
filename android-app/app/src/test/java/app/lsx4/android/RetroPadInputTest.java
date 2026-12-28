package app.lsx4.android;

import static org.junit.Assert.*;
import org.junit.Test;

public class RetroPadInputTest {
    @Test public void allSharedDigitalControlsMap() {
        int[] bits = {1,8,16,32,64,128,1024,2048,4096,8192,16384,32768};
        int[] keys = {109,108,19,22,20,21,102,103,99,96,97,100};
        for (String platform : new String[]{"ps1","psp"}) for (int i=0;i<bits.length;i++)
            assertEquals(keys[i], RetroPadInput.key(platform,bits[i]));
    }
    @Test public void ps1HasDualShockAndPspHasOnlyItsOwnControls() {
        int[] bits={2,4,256,512}, keys={106,107,104,105};
        for(int i=0;i<bits.length;i++) {
            assertEquals(keys[i],RetroPadInput.key("ps1",bits[i]));
            assertEquals(-1,RetroPadInput.key("psp",bits[i]));
        }
        assertTrue(RetroPadInput.hasAxis("ps1",3)); assertFalse(RetroPadInput.hasAxis("psp",2));
    }
    @Test public void fullAnalogRangeAndNeutralAreExact() {
        assertEquals(-1f,RetroPadInput.axis(0),0f); assertEquals(0f,RetroPadInput.axis(128),0f);
        assertEquals(1f,RetroPadInput.axis(255),0f); assertEquals(-1f,RetroPadInput.axis(-50),0f);
        assertEquals(1f,RetroPadInput.axis(500),0f);
    }
    @Test public void physicalPadMatchesTouchSemantics() {
        assertEquals(RetroPadInput.key("psp",0x4000),RetroPadInput.hardwareKey(96));
        assertEquals(RetroPadInput.key("psp",0x2000),RetroPadInput.hardwareKey(97));
        assertEquals(RetroPadInput.key("psp",0x8000),RetroPadInput.hardwareKey(99));
        assertEquals(RetroPadInput.key("psp",0x1000),RetroPadInput.hardwareKey(100));
        assertEquals(108,RetroPadInput.hardwareKey(108));
    }
}
