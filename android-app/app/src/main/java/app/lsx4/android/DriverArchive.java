package app.lsx4.android;

import java.io.BufferedInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.FilterInputStream;
import java.nio.file.Files;
import java.util.zip.Deflater;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;
import org.apache.commons.compress.archivers.ArchiveException;
import org.apache.commons.compress.archivers.ArchiveStreamFactory;
import org.apache.commons.compress.archivers.sevenz.SevenZArchiveEntry;
import org.apache.commons.compress.archivers.sevenz.SevenZFile;
import org.apache.commons.compress.archivers.tar.TarArchiveEntry;
import org.apache.commons.compress.archivers.tar.TarArchiveInputStream;
import org.apache.commons.compress.compressors.CompressorException;
import org.apache.commons.compress.compressors.CompressorStreamFactory;

final class DriverArchive {
    interface NativeExtractor {
        void extract(File archive, File directory, long maxBytes, int maxFiles,
                     int memoryLimitKiB) throws IOException;
    }

    private DriverArchive() { }

    static File normalize(File source, File output, long maxBytes, int maxEntries,
                          NativeExtractor rar) throws IOException {
        return normalize(source, output, maxBytes, maxEntries, rar, null);
    }

    static File normalize(File source, File output, long maxBytes, int maxEntries,
                          NativeExtractor rar, NativeExtractor sevenZip) throws IOException {
        byte[] signature = new byte[8];
        try (InputStream input = new FileInputStream(source)) {
            int count = input.read(signature);
            if (count < 4) throw new IOException("Driver archive is incomplete");
        }
        if (signature[0] == 'P' && signature[1] == 'K') return source;
        Runtime runtime = Runtime.getRuntime();
        int memoryLimit = ArchiveDecoder.memoryLimitKiB(runtime.maxMemory(),
                runtime.totalMemory() - runtime.freeMemory());
        boolean complete = false;
        try (ZipOutputStream zip = new ZipOutputStream(new FileOutputStream(output))) {
            zip.setLevel(Deflater.NO_COMPRESSION);
            Sink sink = new Sink(zip, maxBytes, maxEntries);
            if (signature[0] == '7' && signature[1] == 'z'
                    && signature[2] == (byte) 0xbc && signature[3] == (byte) 0xaf) {
                if (sevenZip != null) {
                    normalizeNative(source, output, sink, maxBytes, maxEntries, memoryLimit, sevenZip);
                } else {
                try (SevenZFile archive = ArchiveDecoder.openSevenZip(source, memoryLimit)) {
                    SevenZArchiveEntry entry;
                    while ((entry = archive.getNextEntry()) != null) {
                        if (entry.getHasWindowsAttributes()
                                && ((entry.getWindowsAttributes() & 0x400) != 0
                                    || ((entry.getWindowsAttributes() >>> 16) & 0170000) == 0120000)) {
                            throw new IOException("Links in driver archives are not supported");
                        }
                        sink.begin(entry.getName(), entry.isDirectory(), entry.getSize());
                        byte[] buffer = new byte[64 * 1024];
                        int count;
                        while ((count = archive.read(buffer)) != -1) sink.write(buffer, count);
                        sink.end();
                    }
                }
                }
            } else if (signature[0] == 'R' && signature[1] == 'a'
                    && signature[2] == 'r' && signature[3] == '!') {
                normalizeNative(source, output, sink, maxBytes, maxEntries, memoryLimit, rar);
            } else {
                normalizeTar(source, sink, memoryLimit);
            }
            zip.finish();
            complete = true;
        } finally {
            if (!complete) Files.deleteIfExists(output.toPath());
        }
        return output;
    }

    private static void normalizeTar(File source, Sink sink, int memoryLimit) throws IOException {
        try (BufferedInputStream raw = new BufferedInputStream(new FileInputStream(source))) {
            InputStream payload = raw;
            String compression = null;
            try {
                compression = CompressorStreamFactory.detect(raw);
            } catch (CompressorException uncompressed) {

            }
            if (compression != null) {
                if (!("gz".equals(compression) || "bzip2".equals(compression)
                        || "xz".equals(compression))) {
                    throw new IOException("Supported driver archives: ZIP, 7z, RAR, TAR, TAR.GZ, TAR.BZ2, TAR.XZ");
                }
                try {
                    payload = new CompressorStreamFactory(false, memoryLimit)
                            .createCompressorInputStream(compression, raw);
                } catch (CompressorException error) {
                    throw new IOException("Cannot decompress driver archive", error);
                }
            }
            try (BufferedInputStream buffered = new BufferedInputStream(new LimitedInput(payload,
                    sink.maxBytes + 2048L * sink.maxEntries + 128 * 1024))) {
                try {
                    if (!"tar".equals(ArchiveStreamFactory.detect(buffered))) {
                        throw new IOException("Driver archive must contain a TAR package");
                    }
                } catch (ArchiveException error) {
                    throw new IOException("Unsupported or damaged driver archive", error);
                }
                try (TarArchiveInputStream archive = new TarArchiveInputStream(buffered) {
                    int headers;
                    @Override protected byte[] readRecord() throws IOException {
                        byte[] record = super.readRecord();
                        if (record != null && !isEOFRecord(record)) {
                            if (++headers > sink.maxEntries) {
                                throw new IOException("Driver archive has too many headers");
                            }
                            TarArchiveEntry header = new TarArchiveEntry(record);
                            if ((header.isPaxHeader() || header.isGlobalPaxHeader()
                                    || header.isGNULongLinkEntry() || header.isGNULongNameEntry())
                                    && header.getSize() > 64 * 1024) {
                                throw new IOException("Driver archive header exceeds metadata limit");
                            }
                        }
                        return record;
                    }
                }) {
                    TarArchiveEntry entry;
                    while ((entry = archive.getNextEntry()) != null) {
                        if (entry.isSymbolicLink() || entry.isLink()
                                || (!entry.isFile() && !entry.isDirectory()) || entry.isSparse()
                                || !archive.canReadEntryData(entry)) {
                            throw new IOException("Driver archive contains a link or unsupported entry");
                        }
                        sink.begin(entry.getName(), entry.isDirectory(), entry.getSize());
                        sink.copy(archive);
                        sink.end();
                    }
                }
            }
        }
    }

    private static final class LimitedInput extends FilterInputStream {
        long remaining;
        LimitedInput(InputStream input, long limit) { super(input); remaining = limit; }
        @Override public int read() throws IOException {
            int value = in.read();
            if (value != -1 && --remaining < 0) throw new IOException("Driver archive exceeds extraction limits");
            return value;
        }
        @Override public int read(byte[] buffer, int offset, int length) throws IOException {
            int count = in.read(buffer, offset, (int) Math.min(length, Math.max(1, remaining)));
            if (count > 0 && (remaining -= count) < 0) throw new IOException("Driver archive exceeds extraction limits");
            return count;
        }
        @Override public long skip(long count) throws IOException {
            byte[] buffer = new byte[8192];
            long skipped = 0;
            while (skipped < count) {
                int read = read(buffer, 0, (int) Math.min(buffer.length, count - skipped));
                if (read == -1) break;
                skipped += read;
            }
            return skipped;
        }
    }

    private static void normalizeNative(File source, File output, Sink sink, long maxBytes,
                                     int maxEntries, int memoryLimit, NativeExtractor extractor)
            throws IOException {
        File directory = Files.createTempDirectory(output.getParentFile().toPath(),
                "lsx4-driver-unpack-").toFile();
        try {
            extractor.extract(source, directory, maxBytes, maxEntries, memoryLimit);
            File[] entries = directory.listFiles();
            if (entries == null || entries.length > maxEntries) {
                throw new IOException("Driver archive has too many entries");
            }
            for (File entry : entries) {
                if (Files.isSymbolicLink(entry.toPath()) || !entry.isFile()) {
                    throw new IOException("Driver archive contains a link or directory");
                }
                sink.begin(entry.getName(), false, entry.length());
                try (InputStream input = new FileInputStream(entry)) { sink.copy(input); }
                sink.end();
            }
        } finally {
            try (java.util.stream.Stream<java.nio.file.Path> paths = Files.walk(directory.toPath())) {
                for (java.nio.file.Path path : (Iterable<java.nio.file.Path>)
                        paths.sorted(java.util.Comparator.reverseOrder())::iterator) {
                    Files.deleteIfExists(path);
                }
            }
        }
    }

    private static final class Sink {
        final ZipOutputStream zip;
        final long maxBytes;
        final int maxEntries;
        long bytes, fileBytes, declared;
        int entries;

        Sink(ZipOutputStream zip, long maxBytes, int maxEntries) {
            this.zip = zip;
            this.maxBytes = maxBytes;
            this.maxEntries = maxEntries;
        }

        void begin(String name, boolean directory, long size) throws IOException {
            if (++entries > maxEntries || size < 0 || size > maxBytes - bytes) {
                throw new IOException("Driver archive exceeds extraction limits");
            }
            if (name == null || name.length() > 4096 || directory || name.indexOf('/') >= 0
                    || name.indexOf('\\') >= 0 || name.indexOf(':') >= 0
                    || name.indexOf('\0') >= 0 || name.equals(".") || name.equals("..")) {
                throw new IOException("Driver archive files must be at the archive root");
            }
            declared = size;
            fileBytes = 0;
            zip.putNextEntry(new ZipEntry(name));
        }

        void write(byte[] buffer, int count) throws IOException {
            if (Thread.currentThread().isInterrupted()) throw new IOException("Driver import cancelled");
            if (count < 0 || count > maxBytes - bytes || count > declared - fileBytes) {
                throw new IOException("Driver archive exceeds extraction limits");
            }
            bytes += count;
            fileBytes += count;
            zip.write(buffer, 0, count);
        }

        void copy(InputStream input) throws IOException {
            byte[] buffer = new byte[64 * 1024];
            int count;
            while ((count = input.read(buffer)) != -1) write(buffer, count);
        }

        void end() throws IOException {
            if (fileBytes != declared) throw new IOException("Driver archive entry is incomplete");
            zip.closeEntry();
        }
    }
}
