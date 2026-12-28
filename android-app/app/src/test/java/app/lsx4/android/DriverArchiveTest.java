package app.lsx4.android;

import static org.junit.Assert.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.zip.*;
import org.apache.commons.compress.archivers.sevenz.*;
import org.apache.commons.compress.archivers.tar.*;
import org.apache.commons.compress.compressors.CompressorStreamFactory;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;
import org.tukaani.xz.LZMA2Options;

public final class DriverArchiveTest {
    @Rule public TemporaryFolder temporary = new TemporaryFolder();
    private static final byte[] DATA = "driver archive test".getBytes(StandardCharsets.UTF_8);
    private static final DriverArchive.NativeExtractor NO_RAR = (a, d, b, n, m) -> {
        throw new IOException("RAR was unexpectedly selected");
    };

    private File normalized(File input) throws IOException {
        return DriverArchive.normalize(input, new File(temporary.getRoot(), "normalized.zip"),
                1 << 20, 10, NO_RAR);
    }

    private void check(File zip) throws IOException {
        try (ZipFile input = new ZipFile(zip)) {
            assertEquals(1, input.size());
            try (InputStream entry = input.getInputStream(input.getEntry("meta.json"))) {
                assertArrayEquals(DATA, entry.readAllBytes());
            }
        }
    }

    @Test public void zipStaysByteForByteUnchanged() throws Exception {
        File input = temporary.newFile("unknown-extension.dat");
        try (ZipOutputStream zip = new ZipOutputStream(new FileOutputStream(input))) {
            zip.putNextEntry(new ZipEntry("meta.json"));
            zip.write(DATA);
            zip.closeEntry();
        }
        byte[] before = Files.readAllBytes(input.toPath());
        assertEquals(input, normalized(input));
        assertArrayEquals(before, Files.readAllBytes(input.toPath()));
        check(input);
    }

    @Test public void sevenZipUsesBoundedRealDecoder() throws Exception {
        File input = temporary.newFile("driver.7z");
        try (SevenZOutputFile archive = new SevenZOutputFile(input)) {
            LZMA2Options options = new LZMA2Options();
            options.setDictSize(1 << 20);
            archive.setContentMethods(java.util.Collections.singletonList(
                    new SevenZMethodConfiguration(SevenZMethod.LZMA2, options)));
            SevenZArchiveEntry entry = new SevenZArchiveEntry();
            entry.setName("meta.json");
            archive.putArchiveEntry(entry);
            archive.write(DATA);
            archive.closeArchiveEntry();
        }
        check(normalized(input));
    }

    private File tar(String name, String compression, String entryName, byte type)
            throws Exception {
        File input = temporary.newFile(name);
        OutputStream stream = new FileOutputStream(input);
        if (compression != null) {
            stream = new CompressorStreamFactory().createCompressorOutputStream(compression, stream);
        }
        try (TarArchiveOutputStream tar = new TarArchiveOutputStream(stream)) {
            TarArchiveEntry entry = new TarArchiveEntry(entryName, type, true);
            if (type == TarConstants.LF_NORMAL) entry.setSize(DATA.length);
            if (type == TarConstants.LF_SYMLINK) entry.setLinkName("/outside");
            tar.putArchiveEntry(entry);
            if (type == TarConstants.LF_NORMAL) tar.write(DATA);
            tar.closeArchiveEntry();
        }
        return input;
    }

    @Test public void tarAndCompressedTarContainersDecode() throws Exception {
        for (String compression : new String[] {null, "gz", "bzip2", "xz"}) {
            check(normalized(tar("driver-" + compression, compression, "meta.json",
                    TarConstants.LF_NORMAL)));
        }
    }

    @Test public void hostilePathsLinksAndBudgetsRefuseAndRemovePartialOutput() throws Exception {
        int index = 0;
        for (String path : new String[] {"../meta.json", "/meta.json", "a/meta.json", "C:meta.json"}) {
            assertRefuses(tar("bad-" + index++, null, path, TarConstants.LF_NORMAL), 1 << 20, 10);
        }
        assertRefuses(tar("symlink", null, "meta.json", TarConstants.LF_SYMLINK), 1 << 20, 10);
        assertRefuses(tar("oversize", "gz", "meta.json", TarConstants.LF_NORMAL), 8, 10);
        assertRefuses(tar("entries", null, "meta.json", TarConstants.LF_NORMAL), 1 << 20, 0);
        File garbage = temporary.newFile("garbage");
        Files.write(garbage.toPath(), DATA);
        assertRefuses(garbage, 1 << 20, 10);
    }

    private void assertRefuses(File source, long bytes, int entries) throws IOException {
        File output = new File(temporary.getRoot(), "rejected.zip");
        try {
            DriverArchive.normalize(source, output, bytes, entries, NO_RAR);
            fail("Unsafe archive accepted: " + source.getName());
        } catch (IOException expected) {
            assertFalse(output.exists());
        }
    }

    @Test public void rarUsesBoundedPrivateStagingAndCleansIt() throws Exception {
        File input = temporary.newFile("driver.rar");
        Files.write(input.toPath(), new byte[] {'R','a','r','!', 0x1a, 7, 1, 0});
        File output = new File(temporary.getRoot(), "rar.zip");
        File[] staging = {null};
        File result = DriverArchive.normalize(input, output, 1 << 20, 10,
                (archive, directory, bytes, entries, memory) -> {
                    assertEquals(input, archive);
                    assertEquals(1 << 20, bytes);
                    assertEquals(10, entries);
                    assertTrue(memory > 0 && memory <= 128 * 1024);
                    staging[0] = directory;
                    Files.write(new File(directory, "meta.json").toPath(), DATA);
                });
        check(result);
        assertFalse(staging[0].exists());
    }

    @Test public void arm64SevenZipUsesTheNativeDecoderRoute() throws Exception {
        File input = temporary.newFile("arm64.7z");
        Files.write(input.toPath(), new byte[] {'7','z',(byte)0xbc,(byte)0xaf, 0x27, 0x1c, 0, 4});
        File output = new File(temporary.getRoot(), "arm64.zip");
        boolean[] called = {false};
        check(DriverArchive.normalize(input, output, 1 << 20, 10, NO_RAR,
                (archive, directory, bytes, entries, memory) -> {
                    called[0] = true;
                    assertTrue(memory > 0 && memory <= 128 * 1024);
                    Files.write(new File(directory, "meta.json").toPath(), DATA);
                }));
        assertTrue(called[0]);
    }
}
