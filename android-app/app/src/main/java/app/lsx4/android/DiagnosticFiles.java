package app.lsx4.android;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.RandomAccessFile;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

final class DiagnosticFiles {
    private DiagnosticFiles() { }

    static long copy(InputStream input, OutputStream output, long limit) throws IOException {
        byte[] buffer = new byte[16384];
        long total = 0;
        while (total < limit) {
            int count = input.read(buffer, 0, (int) Math.min(buffer.length, limit - total));
            if (count < 0) break;
            output.write(buffer, 0, count);
            total += count;
        }
        return total;
    }

    static void replace(File target, byte[] data) throws IOException {
        File temporary = File.createTempFile("diag-", ".tmp", target.getParentFile());
        try {
            try (FileOutputStream output = new FileOutputStream(temporary)) {
                output.write(data);
                output.getFD().sync();
            }
            Files.move(temporary.toPath(), target.toPath(), StandardCopyOption.REPLACE_EXISTING,
                    StandardCopyOption.ATOMIC_MOVE);
        } finally {
            Files.deleteIfExists(temporary.toPath());
        }
    }

    static void rotate(File current, File previous) throws IOException {
        if (current.isFile()) {
            Files.move(current.toPath(), previous.toPath(), StandardCopyOption.REPLACE_EXISTING);
        }
    }

    static void append(File current, File previous, String text, long limit) throws IOException {
        byte[] data = text.getBytes(StandardCharsets.UTF_8);
        if (current.length() + Math.min(data.length, limit) > limit) rotate(current, previous);
        try (FileOutputStream output = new FileOutputStream(current, true)) {
            int count = (int) Math.min(data.length, limit);
            output.write(data, data.length - count, count);
            output.getFD().sync();
        }
    }

    static long zipFile(ZipOutputStream zip, File file, String name, long limit,
                        boolean tail) throws IOException {
        if (!file.isFile() || limit <= 0) return 0;
        zip.putNextEntry(new ZipEntry(name));
        long count;
        if (tail) {
            try (RandomAccessFile input = new RandomAccessFile(file, "r")) {
                input.seek(Math.max(0, input.length() - limit));
                byte[] buffer = new byte[16384];
                count = 0;
                while (count < limit) {
                    int read = input.read(buffer, 0, (int) Math.min(buffer.length, limit - count));
                    if (read < 0) break;
                    zip.write(buffer, 0, read);
                    count += read;
                }
            }
        } else {
            try (InputStream input = new FileInputStream(file)) {
                count = copy(input, zip, limit);
            }
        }
        zip.closeEntry();
        return count;
    }
}
