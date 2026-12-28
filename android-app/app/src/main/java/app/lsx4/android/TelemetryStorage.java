package app.lsx4.android;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.file.Files;


final class TelemetryStorage {
    private TelemetryStorage() { }

    static boolean prepare(File files) {
        if (files == null) return false;
        File probe = null;
        try {
            File directory = new File(files, "datastore/firebaseSessions");


            Files.createDirectories(directory.toPath());
            if (!directory.isDirectory()) return false;
            probe = File.createTempFile("lsx4-storage-", ".tmp", directory);
            try (FileOutputStream output = new FileOutputStream(probe)) {
                output.write(0);
                output.getFD().sync();
            }
            return true;
        } catch (IOException | SecurityException unavailable) {
            return false;
        } finally {
            if (probe != null) {
                try { Files.deleteIfExists(probe.toPath()); }
                catch (IOException | SecurityException ignored) { }
            }
        }
    }
}
