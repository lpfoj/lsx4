package app.lsx4.android;

import java.io.EOFException;
import java.io.IOException;
import java.io.InputStream;
import java.io.InterruptedIOException;
import java.io.OutputStream;
import java.util.function.BooleanSupplier;

final class ThemeAudioProcessor {
    static final int REVISION = 1;
    static final class Profile {
        int bits = 16, hold = 1;
        float lowPass = 18000, highPass, drive = 1, delayMs, wet, chorusMs,
                ringHz, tremoloHz, tremoloDepth, width = 1, noise;
        Profile filter(float high, float low) { highPass = high; lowPass = low; return this; }
        Profile retro(int depth, int step) { bits = depth; hold = step; return this; }
        Profile drive(float value) { drive = value; return this; }
        Profile delay(float millis, float mix, float chorus) { delayMs = millis; wet = mix; chorusMs = chorus; return this; }
        Profile ring(float hz) { ringHz = hz; return this; }
        Profile tremolo(float hz, float depth) { tremoloHz = hz; tremoloDepth = depth; return this; }
        Profile width(float value) { width = value; return this; }
        Profile noise(float value) { noise = value; return this; }
    }
    private static final Profile[] PROFILES = {
            new Profile(),
            new Profile().filter(40, 6500).drive(1.25f).delay(95, .12f, 1),
            new Profile().filter(60, 12000).delay(24, .26f, 5).tremolo(.16f, .08f).width(1.25f),
            new Profile().filter(70, 3800).drive(1.5f).delay(140, .16f, 1).width(.7f),
            new Profile().retro(16, 2).filter(80, 6800).drive(2.4f).width(.65f),
            new Profile().retro(10, 3).filter(250, 3200).ring(72).width(.3f),
            new Profile().filter(90, 10500).delay(235, .34f, 8).width(1.4f),
            new Profile().filter(160, 2700).tremolo(6, .25f).delay(55, .12f, 0),
            new Profile().retro(8, 6).filter(110, 4200).drive(1.7f).width(0),
            new Profile().filter(330, 3100).drive(1.4f).delay(2, .48f, 1.8f).width(0).noise(.0008f),
            new Profile().filter(80, 14000).drive(1.25f).delay(18, .38f, 9).tremolo(.35f, .08f).width(1.6f),
            new Profile().filter(140, 7600).drive(2.8f).delay(72, .18f, 0).tremolo(3, .08f),
            new Profile().filter(35, 3400).delay(175, .22f, 4).tremolo(.11f, .12f).width(1.2f),
            new Profile().filter(45, 5600).drive(1.9f).delay(1.5f, .5f, 1.1f).noise(.00035f)
    };
    static Profile profile(int theme) { return PROFILES[SkinSpec.clampTheme(theme)]; }

    static final class Format {
        final int channels, rate, dataBytes;
        Format(int channels, int rate, int dataBytes) { this.channels = channels; this.rate = rate; this.dataBytes = dataBytes; }
        int frames() { return dataBytes / (channels * 2); }
    }

    static Format readFormat(InputStream input) throws IOException {
        if (integer(input) != 0x46464952) throw new IOException("Not RIFF audio");
        long riffBytes = integer(input) & 0xffffffffL;
        if (riffBytes < 36 || riffBytes > 64 * 1024 * 1024) throw new IOException("Invalid RIFF size");
        if (integer(input) != 0x45564157) throw new IOException("Not WAVE audio");
        int channels = 0, rate = 0; long remaining = riffBytes - 4;
        while (remaining >= 8) {
            int tag = integer(input); long length = integer(input) & 0xffffffffL;
            remaining -= 8;
            if (length > remaining) throw new IOException("Invalid WAVE chunk");
            if (tag == 0x20746d66) {
                if (length < 16 || length > 4096) throw new IOException("Invalid PCM format");
                int encoding = word(input); channels = word(input); rate = integer(input);
                int byteRate = integer(input), alignment = word(input), bits = word(input);
                if (encoding != 1 || channels < 1 || channels > 2 || bits != 16 || rate < 8000 || rate > 192000
                        || alignment != channels * 2 || byteRate != rate * alignment) throw new IOException("Expected PCM16 audio");
                skip(input, length - 16);
            } else if (tag == 0x61746164) {
                if (channels == 0 || length == 0 || length % (channels * 2) != 0) throw new IOException("Invalid PCM data");
                return new Format(channels, rate, (int) length);
            } else skip(input, length);
            if ((length & 1) != 0) skip(input, 1);
            remaining -= length + (length & 1);
        }
        throw new IOException("Missing PCM data");
    }

    static void transform(InputStream input, OutputStream output, int theme, BooleanSupplier current) throws IOException {
        if (SkinSpec.clampTheme(theme) == 0) {
            byte[] bytes = new byte[16384]; int count;
            while ((count = input.read(bytes)) != -1) { check(current); output.write(bytes, 0, count); }
            return;
        }
        Format format = readFormat(input); Profile profile = profile(theme);
        header(output, format);
        int channels = format.channels, frames = format.frames();
        int delaySize = Math.max(2, (int) (format.rate * (profile.delayMs + profile.chorusMs + 2) / 1000) + 2);
        float[][] delay = new float[channels][delaySize];
        float[] low = new float[channels], high = new float[channels], previous = new float[channels], held = new float[channels];
        float lowAlpha = 1 - (float) Math.exp(-2 * Math.PI * Math.min(profile.lowPass, format.rate * .45) / format.rate);
        float highAlpha = (float) Math.exp(-2 * Math.PI * profile.highPass / format.rate);
        float normalizer = profile.drive, levels = (1 << (profile.bits - 1)) - 1;
        int random = 0x58a4, cursor = 0, frame = 0;
        byte[] block = new byte[8192]; float[] sample = new float[channels];
        int fadeFrames = Math.min(format.rate / 100, frames / 2);
        while (frame < frames) {
            check(current);
            int blockFrames = Math.min(block.length / (channels * 2), frames - frame);
            int bytes = blockFrames * channels * 2; read(input, block, bytes);
            for (int index = 0; index < blockFrames; index++, frame++) {
                double time = (double) frame / format.rate;
                float chorus = (float) (.5 + .5 * Math.sin(time * 2 * Math.PI * .37));
                float delayFrames = (profile.delayMs + profile.chorusMs * chorus) * format.rate / 1000;
                float tremolo = 1 - profile.tremoloDepth * (float) (.5 + .5 * Math.sin(time * 2 * Math.PI * profile.tremoloHz));
                for (int channel = 0; channel < channels; channel++) {
                    int at = (index * channels + channel) * 2;
                    float value = (short) ((block[at] & 255) | block[at + 1] << 8) / 32768f;
                    if (frame % profile.hold == 0) held[channel] = value;
                    value = held[channel];
                    high[channel] = highAlpha * (high[channel] + value - previous[channel]); previous[channel] = value;
                    if (profile.highPass > 0) value = high[channel];
                    low[channel] += lowAlpha * (value - low[channel]); value = low[channel];
                    if (profile.drive != 1) value = (float) Math.tanh(value * profile.drive) / normalizer;
                    if (profile.ringHz > 0) value *= .5f + .5f * (float) Math.sin(time * 2 * Math.PI * profile.ringHz);
                    value *= tremolo;
                    delay[channel][cursor] = value;
                    float position = cursor - Math.max(1, delayFrames);
                    if (position < 0) position += delaySize;
                    int first = (int) position, next = (first + 1) % delaySize;
                    float delayed = delay[channel][first] + (delay[channel][next] - delay[channel][first]) * (position - first);
                    value = value * (1 - profile.wet) + delayed * profile.wet;
                    random = random * 1664525 + 1013904223;
                    value += ((random >>> 8) / 8388607.5f - 1) * profile.noise;
                    sample[channel] = Math.round(value * levels) / levels;
                }
                if (channels == 2) {
                    float mid = (sample[0] + sample[1]) * .5f, side = (sample[0] - sample[1]) * .5f * profile.width;
                    sample[0] = mid + side; sample[1] = mid - side;
                }
                float envelope = fadeFrames == 0 ? 1 : Math.min(1f, Math.min(frame, frames - 1 - frame) / (float) fadeFrames);
                for (int channel = 0; channel < channels; channel++) {
                    int at = (index * channels + channel) * 2;
                    int value = Math.round(Math.max(-.96f, Math.min(.96f, sample[channel])) * envelope * 32767);
                    block[at] = (byte) value; block[at + 1] = (byte) (value >> 8);
                }
                cursor = (cursor + 1) % delaySize;
            }
            output.write(block, 0, bytes);
        }
        check(current);
    }
    private static void check(BooleanSupplier current) throws InterruptedIOException {
        if (!current.getAsBoolean() || Thread.currentThread().isInterrupted()) throw new InterruptedIOException("Theme changed");
    }
    private static void header(OutputStream output, Format format) throws IOException {
        integer(output, 0x46464952); integer(output, format.dataBytes + 36); integer(output, 0x45564157);
        integer(output, 0x20746d66); integer(output, 16); word(output, 1); word(output, format.channels);
        integer(output, format.rate); integer(output, format.rate * format.channels * 2);
        word(output, format.channels * 2); word(output, 16); integer(output, 0x61746164); integer(output, format.dataBytes);
    }
    private static int word(InputStream input) throws IOException {
        int a = input.read(), b = input.read(); if ((a | b) < 0) throw new EOFException(); return a | b << 8;
    }
    private static int integer(InputStream input) throws IOException { return word(input) | word(input) << 16; }
    private static void word(OutputStream output, int value) throws IOException { output.write(value); output.write(value >> 8); }
    private static void integer(OutputStream output, int value) throws IOException { word(output, value); word(output, value >> 16); }
    private static void read(InputStream input, byte[] bytes, int length) throws IOException {
        int offset = 0;
        while (offset < length) { int count = input.read(bytes, offset, length - offset); if (count < 0) throw new EOFException(); offset += count; }
    }
    private static void skip(InputStream input, long bytes) throws IOException {
        while (bytes > 0) { long count = input.skip(bytes); if (count == 0) { if (input.read() < 0) throw new EOFException(); count = 1; } bytes -= count; }
    }
}
