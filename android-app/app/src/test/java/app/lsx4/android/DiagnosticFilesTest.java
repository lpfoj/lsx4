package app.lsx4.android;

import org.junit.Test;
import org.junit.Rule;
import org.junit.rules.TemporaryFolder;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.nio.file.Files;
import java.nio.charset.StandardCharsets;
import java.util.zip.ZipInputStream;
import java.util.zip.ZipOutputStream;
import static org.junit.Assert.*;

public class DiagnosticFilesTest {
    @Rule public TemporaryFolder folder = new TemporaryFolder();
    @Test public void boundedCopyPreservesBinary() throws Exception {
        byte[] data = new byte[]{0, 1, -1, 2, 3, 4};
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        assertEquals(4, DiagnosticFiles.copy(new ByteArrayInputStream(data), out, 4));
        assertArrayEquals(new byte[]{0, 1, -1, 2}, out.toByteArray());
    }
    @Test public void replaceIsCompleteAndLeavesNoTemporaryFiles() throws Exception {
        File file = new File(folder.getRoot(), "report");
        DiagnosticFiles.replace(file, new byte[]{1, 2});
        DiagnosticFiles.replace(file, new byte[]{3});
        assertArrayEquals(new byte[]{3}, Files.readAllBytes(file.toPath()));
        assertEquals(1, folder.getRoot().listFiles().length);
    }
    @Test public void ringRotatesBeforeOverflow() throws Exception {
        File current = new File(folder.getRoot(), "current");
        File previous = new File(folder.getRoot(), "previous");
        DiagnosticFiles.append(current, previous, "123456", 8);
        DiagnosticFiles.append(current, previous, "abc", 8);
        assertEquals("123456", new String(Files.readAllBytes(previous.toPath()), StandardCharsets.UTF_8));
        assertEquals("abc", new String(Files.readAllBytes(current.toPath()), StandardCharsets.UTF_8));
    }
    @Test public void oversizedBatchCannotExceedRingBound() throws Exception {
        File current = new File(folder.getRoot(), "current");
        DiagnosticFiles.append(current, new File(folder.getRoot(), "previous"), "0123456789", 4);
        assertEquals("6789", new String(Files.readAllBytes(current.toPath()), StandardCharsets.UTF_8));
    }
    @Test public void tombstoneZipKeepsPrefixAndCompleteBinary() throws Exception {
        File file = folder.newFile();
        byte[] data = new byte[]{8, -1, 0, 2};
        Files.write(file.toPath(), data);
        ByteArrayOutputStream result = new ByteArrayOutputStream();
        try (ZipOutputStream zip = new ZipOutputStream(result)) {
            assertEquals(4, DiagnosticFiles.zipFile(zip, file, "crash.pb", 8, false));
        }
        try (ZipInputStream zip = new ZipInputStream(new ByteArrayInputStream(result.toByteArray()))) {
            assertEquals("crash.pb", zip.getNextEntry().getName());
            ByteArrayOutputStream decoded = new ByteArrayOutputStream();
            DiagnosticFiles.copy(zip, decoded, 8);
            assertArrayEquals(data, decoded.toByteArray());
        }
    }
    @Test public void textExportKeepsRecentTail() throws Exception {
        File file = folder.newFile();
        Files.write(file.toPath(), "old-new".getBytes(StandardCharsets.UTF_8));
        ByteArrayOutputStream result = new ByteArrayOutputStream();
        try (ZipOutputStream zip = new ZipOutputStream(result)) {
            DiagnosticFiles.zipFile(zip, file, "log.txt", 3, true);
        }
        try (ZipInputStream zip = new ZipInputStream(new ByteArrayInputStream(result.toByteArray()))) {
            zip.getNextEntry();
            ByteArrayOutputStream decoded = new ByteArrayOutputStream();
            DiagnosticFiles.copy(zip, decoded, 8);
            assertEquals("new", decoded.toString("UTF-8"));
        }
    }
}
