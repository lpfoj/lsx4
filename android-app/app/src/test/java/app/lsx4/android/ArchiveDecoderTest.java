package app.lsx4.android;

import static org.junit.Assert.*;

import java.io.File;
import java.nio.charset.StandardCharsets;
import org.apache.commons.compress.MemoryLimitException;
import org.apache.commons.compress.archivers.sevenz.SevenZArchiveEntry;
import org.apache.commons.compress.archivers.sevenz.SevenZFile;
import org.apache.commons.compress.archivers.sevenz.SevenZMethod;
import org.apache.commons.compress.archivers.sevenz.SevenZMethodConfiguration;
import org.apache.commons.compress.archivers.sevenz.SevenZOutputFile;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;
import org.tukaani.xz.LZMA2Options;

public final class ArchiveDecoderTest {
    @Rule public TemporaryFolder temporary = new TemporaryFolder();

    @Test public void budgetReservesHeapForTheLibraryAndUi() {
        assertEquals(128 * 1024, ArchiveDecoder.memoryLimitKiB(1024L << 20, 0));
        assertEquals(32 * 1024, ArchiveDecoder.memoryLimitKiB(256L << 20, 128L << 20));
        assertEquals(1, ArchiveDecoder.memoryLimitKiB(128L << 20, 128L << 20));
        assertEquals(1, ArchiveDecoder.memoryLimitKiB(128L << 20, 256L << 20));
    }

    private File archive() throws Exception {
        File file = temporary.newFile("small-game.7z");
        LZMA2Options options = new LZMA2Options();
        options.setDictSize(1 << 20);
        try (SevenZOutputFile output = new SevenZOutputFile(file)) {
            output.setContentMethods(java.util.Collections.singletonList(
                    new SevenZMethodConfiguration(SevenZMethod.LZMA2, options)));
            SevenZArchiveEntry entry = new SevenZArchiveEntry();
            entry.setName("example.txt");
            output.putArchiveEntry(entry);
            output.write("decoder test".getBytes(StandardCharsets.UTF_8));
            output.closeArchiveEntry();
        }
        return file;
    }

    @Test public void ordinaryArchiveStillDecodesWithRealXzDependency() throws Exception {
        try (SevenZFile input = ArchiveDecoder.openSevenZip(archive(), 8 * 1024)) {
            assertEquals("example.txt", input.getNextEntry().getName());
            byte[] data = new byte[12];
            assertEquals(12, input.read(data));
            assertEquals("decoder test", new String(data, StandardCharsets.UTF_8));
            assertNull(input.getNextEntry());
        }
    }

    @Test public void oversizedDictionaryRefusesBeforeAllocatingIt() throws Exception {
        try (SevenZFile input = ArchiveDecoder.openSevenZip(archive(), 512)) {
            input.getNextEntry();
            fail("Dictionary over budget was allocated");
        } catch (MemoryLimitException expected) {
            assertTrue(expected.getMemoryNeededInKb() > expected.getMemoryLimitInKb());
        }
    }
}
