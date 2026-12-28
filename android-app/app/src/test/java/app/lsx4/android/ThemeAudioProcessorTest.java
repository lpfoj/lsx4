package app.lsx4.android;

import org.junit.Test;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InterruptedIOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;
import static org.junit.Assert.*;

public class ThemeAudioProcessorTest {
    private static byte[] fixture(int rate, int frames, int channels) {
        ByteBuffer bytes = ByteBuffer.allocate(44 + frames * channels * 2).order(ByteOrder.LITTLE_ENDIAN);
        bytes.putInt(0x46464952).putInt(bytes.capacity()-8).putInt(0x45564157).putInt(0x20746d66).putInt(16);
        bytes.putShort((short)1).putShort((short)channels).putInt(rate).putInt(rate*channels*2);
        bytes.putShort((short)(channels*2)).putShort((short)16).putInt(0x61746164).putInt(frames*channels*2);
        for (int frame = 0; frame < frames; frame++) for (int channel = 0; channel < channels; channel++) {
            double time = (double) frame / rate;
            bytes.putShort((short) (14000 * Math.sin(2*Math.PI*(220+channel*110)*time)
                    + 5000*Math.sin(2*Math.PI*1100*time)));
        }
        return bytes.array();
    }
    private static byte[] transform(byte[] source, int theme) throws IOException {
        ByteArrayOutputStream output = new ByteArrayOutputStream();
        ThemeAudioProcessor.transform(new ByteArrayInputStream(source), output, theme, () -> true);
        return output.toByteArray();
    }
    @Test public void originalRemainsByteExactAndAllThirteenVariantsAreDistinct() throws Exception {
        byte[] original = fixture(16000, 16000, 2);
        assertArrayEquals(original, transform(original, 0));
        Set<Integer> variants = new HashSet<>(); variants.add(Arrays.hashCode(original));
        for (int theme = 1; theme < 14; theme++) {
            byte[] output = transform(original, theme);
            assertEquals(original.length, output.length);
            assertArrayEquals(output, transform(original, theme));
            assertTrue("distinct profile " + theme, variants.add(Arrays.hashCode(output)));
            ThemeAudioProcessor.Format format = ThemeAudioProcessor.readFormat(new ByteArrayInputStream(output));
            assertEquals(16000, format.rate); assertEquals(2, format.channels); assertEquals(16000, format.frames());
            ByteBuffer samples = ByteBuffer.wrap(output).order(ByteOrder.LITTLE_ENDIAN); samples.position(44);
            while (samples.hasRemaining()) assertTrue(Math.abs((int) samples.getShort()) <= 31457);
            assertEquals(0, output[44]); assertEquals(0, output[45]);
            assertEquals(0, output[output.length-1]); assertEquals(0, output[output.length-2]);
        }
        assertEquals(16, ThemeAudioProcessor.profile(4).bits);
        assertEquals(8, ThemeAudioProcessor.profile(8).bits);
    }
    @Test public void monoAndVeryShortTracksRetainValidPcm16() throws Exception {
        for (int frames : new int[]{1, 2, 16, 1024}) for (int theme = 1; theme < 14; theme++) {
            byte[] output = transform(fixture(8000, frames, 1), theme);
            assertEquals(frames, ThemeAudioProcessor.readFormat(new ByteArrayInputStream(output)).frames());
        }
    }
    @Test public void cancellationAbortsRatherThanPublishingWrongTheme() throws Exception {
        for (int theme : new int[]{0, 4, 10}) {
            try {
                ThemeAudioProcessor.transform(new ByteArrayInputStream(fixture(8000, 8000, 2)),
                        new ByteArrayOutputStream(), theme, () -> false);
                fail("expected cancellation");
            } catch (InterruptedIOException expected) { }
        }
    }
    @Test public void malformedAndUnsupportedAudioFailWithoutUnboundedAllocations() throws Exception {
        byte[] original = fixture(8000, 100, 2);
        for (int offset : new int[]{0, 8, 20, 22, 34, 40}) {
            byte[] damaged = original.clone(); damaged[offset] = (byte) 255;
            try { transform(damaged, 4); fail("bad format " + offset); }
            catch (IOException expected) { }
        }
        try { transform(Arrays.copyOf(original, original.length - 1), 10); fail("truncated PCM"); }
        catch (IOException expected) { }
    }
    @Test public void bundledCompositionIsTheSameFiftySecondStereoSource() throws Exception {
        byte[] original = Files.readAllBytes(Paths.get("src/main/res/raw/menu_ambient.wav"));
        ThemeAudioProcessor.Format format = ThemeAudioProcessor.readFormat(new ByteArrayInputStream(original));
        assertEquals(44100, format.rate); assertEquals(2, format.channels); assertEquals(2205000, format.frames());
        assertArrayEquals(original, transform(original, 0));
        byte[] retro = transform(original, 4);
        assertEquals(original.length, retro.length); assertFalse(Arrays.equals(original, retro));
    }
}
